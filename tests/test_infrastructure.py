import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from django.test import override_settings
from django.urls import path
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from config.urls import urlpatterns as real_routes
from core.models import TimestampedModel
from core.pagination import EventPagination


class Sample(APIView):
    def get(self, request):
        pages = EventPagination()
        rows = pages.paginate_queryset(range(205), request)
        return pages.get_paginated_response(rows)


class Public(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if request.data:
            raise ValidationError({"email": ["Invalid email"]})
        raise RuntimeError("private details")


urlpatterns = [
    path("sample", Sample.as_view()),
    path("public", Public.as_view()),
    *real_routes,
]


@pytest.fixture(autouse=True)
def routes():
    with override_settings(ROOT_URLCONF=__name__):
        yield


@pytest.fixture
def signed(api_client):
    api_client.force_authenticate(user=SimpleNamespace(pk=1, is_authenticated=True))
    return api_client


@pytest.mark.parametrize(
    "url,status,code",
    [
        ("/missing", 404, "not_found"),
        ("/sample", 401, "not_authenticated"),
        ("/health", 405, "method_not_allowed"),
    ],
)
def test_error_contract(api_client, url, status, code):
    response = api_client.post(url)
    assert response.status_code == status
    assert set(response.json()) == {"detail", "code"}
    assert response.json()["code"] == code
    if status == 401:
        assert response["WWW-Authenticate"].startswith("Bearer")


def test_bad_jwt(api_client):
    response = api_client.get("/sample", HTTP_AUTHORIZATION="Bearer invalid")
    assert response.status_code == 401
    assert response.json()["code"] == "token_not_valid"


def test_errors(api_client):
    malformed = api_client.post("/public", "{", content_type="application/json")
    assert malformed.status_code == 400
    assert malformed.json()["code"] == "parse_error"
    invalid = api_client.post("/public", {"email": "x"}, format="json")
    assert invalid.json() == {
        "detail": "email: Invalid email",
        "code": "validation_error",
    }
    failure = api_client.post("/public", {}, format="json")
    assert failure.status_code == 500
    assert failure.json() == {
        "detail": "Internal server error",
        "code": "internal_error",
    }


@pytest.mark.parametrize(
    "size,count", [("0", 20), ("-2", 20), ("abc", 20), ("1000", 100), ("1", 1)]
)
def test_first_page(signed, size, count):
    data = signed.get("/sample", {"page_size": size}).json()
    assert set(data) == {"count", "next", "previous", "results"}
    assert data["count"] == 205 and data["previous"] is None
    assert "page=2" in data["next"]
    assert data["results"] == list(range(count))


def test_last_page(signed):
    data = signed.get("/sample?page=last").json()
    assert data["next"] is None and data["previous"]
    assert data["results"] == list(range(200, 205))


@pytest.mark.parametrize("page", ["-1", "0", "12", "abc"])
def test_invalid_page(signed, page):
    response = signed.get("/sample", {"page": page})
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.parametrize("authenticated", [True, False])
def test_throttle_boundary(api_client, authenticated):
    if authenticated:
        api_client.force_authenticate(
            user=SimpleNamespace(pk=22, is_authenticated=True)
        )
    limit = 300 if authenticated else 60
    for _ in range(limit):
        assert (
            api_client.post("/public", {"email": "bad"}, format="json").status_code
            == 400
        )
    response = api_client.post("/public")
    assert response.status_code == 429
    assert response.json()["code"] == "throttled"
    assert int(response["Retry-After"]) > 0


def test_version(signed):
    assert (
        signed.get("/sample", HTTP_ACCEPT="application/json; version=1").status_code
        == 200
    )
    assert (
        signed.get("/sample", HTTP_ACCEPT="application/json; version=2").status_code
        == 406
    )


def test_docs(api_client):
    assert b"SwaggerUIBundle" in api_client.get("/docs").content
    schema = api_client.get("/schema?format=json").json()
    assert "503" in schema["paths"]["/health"]["get"]["responses"]


def test_timestamp_contract(settings):
    assert settings.USE_TZ and settings.TIME_ZONE == "UTC"
    assert TimestampedModel._meta.abstract
    assert TimestampedModel._meta.get_field("created_at").auto_now_add
    assert TimestampedModel._meta.get_field("updated_at").auto_now


@pytest.mark.parametrize("hosts", ["", "*", "events.example.test"])
def test_production_settings(hosts):
    env = dict(
        os.environ,
        ALLOWED_HOSTS=hosts,
        SECRET_KEY="x" * 55,
        DATABASE_URL="postgresql://qa:dummy@db/qa",
        EMAIL_PROVIDER="brevo",
        BREVO_API_KEY="dummy",
        DEFAULT_FROM_EMAIL="qa@example.test",
        CRON_SECRET="y" * 48,
        RENDER_EXTERNAL_HOSTNAME="",
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from config.settings.production import DEBUG; assert not DEBUG",
        ],
        env=env,
        capture_output=True,
    )
    if hosts == "events.example.test":
        assert result.returncode == 0
    else:
        assert b"ImproperlyConfigured" in result.stderr


def test_root_opens_docs_without_forwarding_query(client):
    response = client.get("/?next=https://example.org")
    assert response.status_code == 302
    assert response.url == "/docs"
