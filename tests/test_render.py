import json
import runpy
from datetime import timedelta
from http.client import HTTPException
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from apps.accounts.models import UserProfile
from apps.enrollments.models import Enrollment
from apps.events.models import Event
from apps.notifications.models import Delivery

URL = "/internal/notifications/dispatch"


@pytest.fixture
def render_env(monkeypatch):
    for key, value in {
        "ALLOWED_HOSTS": "app.example.test",
        "DATABASE_URL": "postgres://demo:a%40bc@db.example.test:5432/postgres?sslmode=require",
        "REDIS_URL": "rediss://default:dummy@redis.example.test:6379/0",
        "SECRET_KEY": "s" * 64,
        "CRON_SECRET": "c" * 64,
        "EMAIL_PROVIDER": "brevo",
        "DEFAULT_FROM_EMAIL": "qa@example.test",
        "BREVO_API_KEY": "dummy",
    }.items():
        monkeypatch.setenv(key, value)
    return lambda: runpy.run_module("config.settings.production")


def test_render_connections(render_env, monkeypatch):
    cfg = render_env()
    db = cfg["DATABASES"]["default"]
    assert db["OPTIONS"]["sslmode"] == "require" and db["PASSWORD"] == "a@bc"
    assert cfg["CACHES"]["default"]["LOCATION"].startswith("rediss://")
    monkeypatch.delenv("REDIS_URL")
    assert render_env()["CACHES"]["default"]["BACKEND"].endswith("LocMemCache")


@pytest.mark.parametrize(
    "name,value",
    [
        ("DATABASE_URL", "broken"),
        ("DATABASE_URL", "postgres://host/db"),
        ("REDIS_URL", "redis://example.test:6379"),
        ("EMAIL_PROVIDER", "smtp"),
        ("BREVO_API_KEY", ""),
        ("CRON_SECRET", "short"),
        ("CRON_SECRET", "s" * 64),
    ],
)
def test_render_invalid_config(render_env, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ImproperlyConfigured):
        render_env()


@pytest.fixture
def brevo(settings):
    settings.EMAIL_BACKEND = "apps.notifications.brevo.BrevoBackend"
    settings.DEFAULT_FROM_EMAIL = "demo@example.test"
    settings.DEFAULT_FROM_NAME = "Demo"
    settings.BREVO_API_KEY = "dummy-key"
    with patch("apps.notifications.brevo.HTTPSConnection") as connection:
        session = connection.return_value
        session.getresponse.return_value.status = 201
        yield session


def test_email_payload(brevo):
    assert mail.get_connection().send_messages([mail.EmailMessage(to=[])]) == 0
    assert mail.send_mail("Subject", "Message", None, ["user@example.test"]) == 1
    args, kwargs = brevo.request.call_args
    assert args == ("POST", "/v3/smtp/email")
    assert kwargs["headers"]["api-key"] == "dummy-key"
    assert json.loads(kwargs["body"]) == {
        "sender": {"name": "Demo", "email": "demo@example.test"},
        "to": [{"email": "user@example.test"}],
        "subject": "Subject",
        "textContent": "Message",
    }
    assert mail.send_mail("Empty", "Body", None, []) == 0
    brevo.close.assert_called_once()


@pytest.mark.parametrize("status", [401, 429, 500])
def test_brevo_error_rolls_back(db, api_client, brevo, status):
    brevo.getresponse.return_value.status = status
    result = api_client.post(
        "/auth/signup",
        {
            "email": "guest@example.test",
            "role": "Seeker",
            "password": "Local-Check!520",
        },
        format="json",
    )
    assert result.status_code == 503 and result.json()["code"] == "delivery_failed"
    assert not User.objects.exists() and b"dummy-key" not in result.content


def test_transport_error(brevo):
    brevo.request.side_effect = HTTPException("private")
    assert (
        mail.send_mail("test", "hello", None, ["a@example.test"], fail_silently=True)
        == 0
    )
    with pytest.raises(OSError, match="Transactional email failed"):
        mail.send_mail("test", "hello", None, ["a@example.test"])


@pytest.mark.parametrize(
    "key,header",
    [("", "Bearer "), ("key", ""), ("key", "Bearer wrong"), ("key", "key")],
)
def test_scheduler_auth(api_client, settings, key, header):
    settings.CRON_SECRET = key
    assert api_client.post(URL, HTTP_AUTHORIZATION=header).status_code == 403
    assert api_client.get(URL).status_code == 405


@pytest.mark.django_db
def test_bounded_scheduler(settings, api_client, brevo):
    settings.CRON_SECRET = "local-test"
    host = User.objects.create_user("host")
    now = timezone.now()
    event = Event.objects.create(
        created_by=host,
        title="Demo",
        starts_at=now + timedelta(minutes=50),
        ends_at=now + timedelta(hours=2),
    )
    for i in range(3):
        user = User.objects.create_user(f"user{i}")
        UserProfile.objects.create(
            user=user, verified=True, role="Seeker", email=f"guest{i}@example.test"
        )
        Enrollment.objects.create(event=event, seeker=user)
    Enrollment.objects.update(created_at=now - timedelta(minutes=70))
    for n in (2, 1, 0):
        result = api_client.post(URL, HTTP_AUTHORIZATION="Bearer local-test")
        assert result.json() == {"processed": {"reminder": n, "follow_up": n}}
    assert brevo.request.call_count == Delivery.objects.count() == 6
