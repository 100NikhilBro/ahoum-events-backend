import re
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.notifications.tasks import dispatch_due

pytestmark = pytest.mark.django_db


def private(response):
    assert "no-store" in response["Cache-Control"]
    assert "private" in response["Cache-Control"]
    assert "Authorization" in response["Vary"]


def register(name, role, outbox):
    client = APIClient(enforce_csrf_checks=True)
    email = f"{name}@example.test"
    login = {"email": email, "password": "Local-Workflow.84!"}
    signup = client.post("/auth/signup", {**login, "role": role}, format="json")
    assert signup.status_code == 201
    assert outbox[-1].to == [email]
    otp = re.search(r"\b\d{6}\b", outbox[-1].body).group()
    assert (
        client.post(
            "/auth/verify-email", {"email": email, "otp": otp}, format="json"
        ).status_code
        == 200
    )
    response = client.post("/auth/login", login, format="json")
    private(response)
    tokens = response.json()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens["access"])
    me = client.get("/auth/me")
    private(me)
    assert me.json() == {"email": email, "role": role}
    return client, tokens["refresh"]


def test_complete_booking_journey(mailoutbox):
    host, _ = register("host", "Facilitator", mailoutbox)
    first, _ = register("first", "Seeker", mailoutbox)
    second, refresh = register("second", "Seeker", mailoutbox)
    mailoutbox.clear()
    now = timezone.now()
    data = dict(
        title="Sunrise Yoga",
        description="Outdoor practice",
        language="Hindi",
        location="Delhi",
        starts_at=now + timedelta(hours=3),
        ends_at=now + timedelta(hours=4),
        capacity=1,
    )
    created = host.post("/events", data, format="json")
    assert created.status_code == 201
    pk = created.json()["id"]
    search = second.get(
        "/events",
        {
            "location": "delhi",
            "q": "yoga",
            "language": "hindi",
            "starts_after": now.isoformat(),
        },
    )
    private(search)
    assert [r["id"] for r in search.json()["results"]] == [pk]
    path = f"/events/{pk}"
    assert first.post(path + "/enroll").status_code == 201
    assert second.post(path + "/enroll").json()["code"] == "event_full"
    assert second.delete(path).status_code == 403
    assert first.post(path + "/cancel-enrollment").status_code == 200
    assert second.post(path + "/enroll").status_code == 201
    assert first.get("/enrollments/upcoming").json()["count"] == 0
    stats = host.get("/events/mine").json()["results"][0]
    assert (stats["total_enrollments"], stats["available_seats"]) == (1, 0)
    with patch(
        "apps.notifications.services.timezone.now",
        return_value=now + timedelta(hours=2),
    ):
        dispatch_due()
        dispatch_due()
    assert sorted(m.subject for m in mailoutbox) == [
        "Event reminder",
        "Your enrollment follow-up",
    ]
    assert all(m.to == ["second@example.test"] for m in mailoutbox)
    with patch(
        "apps.enrollments.selectors.timezone.now", return_value=now + timedelta(hours=5)
    ):
        assert second.get("/enrollments/upcoming").json()["count"] == 0
        assert second.get("/enrollments/past").json()["results"][0]["event"]["id"] == pk
    rotated = second.post("/auth/refresh", {"refresh": refresh}, format="json")
    private(rotated)
    second.credentials(HTTP_AUTHORIZATION="Bearer " + rotated.json()["access"])
    payload = {"refresh": rotated.json()["refresh"]}
    assert second.post("/auth/logout", payload, format="json").status_code == 204
    assert second.post("/auth/refresh", payload, format="json").status_code == 401
    assert host.delete(path).status_code == 204


@pytest.mark.parametrize(
    "path", ["/auth/login", "/auth/signup", "/auth/refresh", "/auth/verify-email"]
)
def test_invalid_request_not_cached(api_client, path):
    response = api_client.post(path, "{", content_type="application/json")
    assert response.status_code == 400
    private(response)
    assert response.json()["code"] == "parse_error"


@pytest.mark.parametrize(
    "path",
    [
        "/events",
        "/events/mine",
        "/enrollments/past",
        "/enrollments/upcoming",
        "/auth/me",
    ],
)
def test_bad_session_no_cache(api_client, path):
    response = api_client.get(path, HTTP_AUTHORIZATION="Bearer invalid")
    assert response.status_code == 401
    private(response)
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["X-Frame-Options"] == "DENY"


def test_https_policy(settings, api_client):
    settings.SECURE_SSL_REDIRECT = True
    settings.SECURE_HSTS_SECONDS = 300
    assert api_client.get("/health").status_code == 301
    assert (
        api_client.get("/health", secure=True)["Strict-Transport-Security"]
        == "max-age=300"
    )
