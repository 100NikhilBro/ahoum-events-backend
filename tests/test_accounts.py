import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from urllib.request import urlopen
from uuid import uuid4

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.db import IntegrityError, connections
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import EmailOTP
from apps.accounts.services.verification import register

pytestmark = pytest.mark.django_db
EMAIL = "test@example.test"
LOGIN = {"email": EMAIL, "password": "Local-mountain!513"}
SIGNUP = {**LOGIN, "role": "Seeker"}


def post(client, path, data, status=200, code=None):
    response = client.post("/auth/" + path, data, format="json")
    assert response.status_code == status, response.content
    if code:
        assert set(response.json()) == {"detail", "code"}
        assert response.json()["code"] == code
    return response


def latest():
    return re.search(r"\b[0-9]{6}\b", mail.outbox[-1].body).group()


@pytest.fixture
def pending(api_client):
    post(api_client, "signup", SIGNUP, 201)
    return {"email": EMAIL, "otp": latest()}


@pytest.fixture
def verified(api_client, pending):
    post(api_client, "verify-email", pending)
    return post(api_client, "login", LOGIN).json()


@pytest.mark.parametrize("role", ["Seeker", "Facilitator"])
def test_signup(api_client, role):
    with patch("apps.accounts.services.verification.secrets.randbelow", return_value=7):
        post(
            api_client, "signup", {**SIGNUP, "role": role, "email": EMAIL.upper()}, 201
        )
    user = User.objects.get()
    assert user.email == EMAIL and user.username != EMAIL and user.username
    assert user.check_password(LOGIN["password"])
    assert (
        not user.is_active and not user.profile.verified and user.profile.role == role
    )
    assert mail.outbox[0].to == [EMAIL] and latest() == "000007"
    record = EmailOTP.objects.get()
    assert record.digest != latest() and len(record.digest) == 64
    assert 290 < (record.expires_at - timezone.now()).total_seconds() <= 300
    post(api_client, "login", LOGIN, 403, "email_unverified")
    post(api_client, "verify-email", {"email": EMAIL.upper(), "otp": latest()})
    user.refresh_from_db()
    assert user.is_active and user.profile.verified and not EmailOTP.objects.exists()


@pytest.mark.parametrize(
    "bad",
    [
        {"username": "neo"},
        {"is_staff": True},
        {"role": "Admin"},
        {"role": ""},
        {"password": "abc"},
        {"password": "123456789012"},
        {"password": "password"},
        {"email": "bad"},
        {"email": None},
        {"password": "x" * 129},
    ],
)
def test_bad_signup(api_client, bad):
    post(api_client, "signup", {**SIGNUP, **bad}, 400, "validation_error")
    assert not User.objects.exists()


@pytest.mark.parametrize(
    "path", ["signup", "verify-email", "login", "resend-otp", "refresh"]
)
def test_missing_fields(api_client, path):
    post(api_client, path, {}, 400, "validation_error")


def test_duplicate(api_client, pending):
    post(
        api_client, "signup", {**SIGNUP, "email": EMAIL.upper()}, 400, "duplicate_email"
    )
    assert User.objects.count() == len(mail.outbox) == 1
    post(api_client, "verify-email", pending)


@pytest.mark.parametrize(
    "otp", ["", "12345", "1234567", "abcdef", "１２３４５６", " 123456", None]
)
def test_otp_format(api_client, otp):
    post(
        api_client,
        "verify-email",
        {"email": EMAIL, "otp": otp},
        400,
        "validation_error",
    )


def test_lockout(api_client, pending):
    wrong = {**pending, "otp": f"{(int(pending['otp']) + 1) % 1000000:06}"}
    for i in range(5):
        post(api_client, "verify-email", wrong, 400, "invalid_otp")
        assert EmailOTP.objects.get().attempts == i + 1
    post(api_client, "verify-email", pending, 400, "otp_locked")
    assert not User.objects.get().is_active


def test_resend(api_client, pending):
    data = {"email": EMAIL}
    assert (
        int(post(api_client, "resend-otp", data, 429, "throttled")["Retry-After"]) > 0
    )
    EmailOTP.objects.update(expires_at=timezone.now(), attempts=2)
    post(api_client, "verify-email", pending, 400, "otp_expired")
    with patch(
        "apps.accounts.services.verification.secrets.randbelow",
        return_value=(int(pending["otp"]) + 1) % 1000000,
    ):
        post(api_client, "resend-otp", data)
    assert EmailOTP.objects.get().attempts == 0
    post(api_client, "verify-email", pending, 400, "invalid_otp")
    post(api_client, "verify-email", {**data, "otp": latest()})
    post(
        api_client,
        "verify-email",
        {**data, "otp": latest()},
        400,
        "verification_unavailable",
    )
    post(api_client, "resend-otp", data, 400, "verification_unavailable")


@pytest.mark.parametrize("result", [0, OSError("private")])
def test_failed_delivery(api_client, result):
    with patch("apps.accounts.services.verification.send_mail", side_effect=[result]):
        post(api_client, "signup", SIGNUP, 503, "delivery_failed")
    assert not User.objects.exists() and not EmailOTP.objects.exists()


def test_failed_resend(api_client, pending):
    EmailOTP.objects.update(expires_at=timezone.now() + timedelta(seconds=100))
    with patch("apps.accounts.services.verification.send_mail", return_value=0):
        post(api_client, "resend-otp", {"email": EMAIL}, 503, "delivery_failed")
    post(api_client, "verify-email", pending)


def test_credentials(api_client, verified):
    post(
        api_client,
        "login",
        {**LOGIN, "email": "unknown@example.test"},
        401,
        "invalid_credentials",
    )
    post(api_client, "login", {**LOGIN, "password": "oops"}, 401, "invalid_credentials")
    User.objects.update(is_active=False)
    post(api_client, "login", LOGIN, 403, "account_disabled")
    post(api_client, "refresh", verified, 401, "token_not_valid")


def test_rotation_logout(api_client, verified):
    assert set(verified) == {"access", "refresh"}
    assert AccessToken(verified["access"]).lifetime == timedelta(minutes=15)
    assert RefreshToken(verified["refresh"]).lifetime == timedelta(days=7)
    post(api_client, "logout", verified, 401, "not_authenticated")
    rotated = post(api_client, "refresh", verified).json()
    assert rotated["refresh"] != verified["refresh"]
    post(api_client, "refresh", verified, 401, "token_not_valid")
    api_client.credentials(HTTP_AUTHORIZATION="Bearer " + rotated["access"])
    post(api_client, "logout", rotated, 204)
    post(api_client, "logout", rotated, 401, "token_not_valid")
    post(api_client, "refresh", rotated, 401, "token_not_valid")


def test_expired_and_invalid(api_client, verified):
    token = RefreshToken(verified["refresh"])
    token.set_exp(lifetime=timedelta(seconds=-1))
    for raw in [str(token), verified["access"], "bad-token"]:
        post(api_client, "refresh", {"refresh": raw}, 401, "token_not_valid")
    access = AccessToken(verified["access"])
    access.set_exp(lifetime=timedelta(seconds=-1))
    api_client.credentials(HTTP_AUTHORIZATION="Bearer " + str(access))
    post(api_client, "logout", verified, 401, "token_not_valid")


def test_foreign_logout(api_client, verified):
    other = User.objects.create_user("other")
    api_client.force_authenticate(user=other)
    post(api_client, "logout", verified, 403, "wrong_owner")
    post(api_client, "refresh", verified)


@pytest.mark.django_db(transaction=True)
def test_concurrent_actions(api_client):
    def race(path, data):
        barrier = Barrier(2)

        def send(_):
            try:
                barrier.wait(timeout=5)
                return (
                    APIClient().post("/auth/" + path, data, format="json").status_code
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return sorted(pool.map(send, range(2)))

    assert race("signup", SIGNUP) == [201, 400]
    assert User.objects.count() == 1
    assert race("verify-email", {"email": EMAIL, "otp": latest()}) == [200, 400]
    pair = post(api_client, "login", LOGIN).json()
    assert race("refresh", pair) == [200, 401]


def test_unrelated_integrity_error():
    with patch.object(
        User.objects, "create_user", side_effect=IntegrityError("unrelated")
    ):
        with pytest.raises(IntegrityError, match="unrelated"):
            register(**SIGNUP)


def test_resend_draws_new_code_on_collision(api_client, pending):
    EmailOTP.objects.update(expires_at=timezone.now())
    original = int(pending["otp"])
    with patch(
        "apps.accounts.services.verification.secrets.randbelow",
        side_effect=[original, (original + 1) % 1000000],
    ):
        post(api_client, "resend-otp", {"email": EMAIL})
    assert latest() != pending["otp"]


def test_mailpit_signup_to_login(settings, api_client):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    email = f"signup-{uuid4().hex}@example.test"
    post(api_client, "signup", {**SIGNUP, "email": email}, 201)
    with urlopen(
        f"http://mailpit:8025/api/v1/search?query=to:{email}", timeout=5
    ) as response:
        (message,) = json.load(response)["messages"]
    assert message["To"][0]["Address"] == email
    code = re.search(r"\b[0-9]{6}\b", message["Snippet"]).group()
    post(api_client, "verify-email", {"email": email, "otp": code})
    assert "access" in post(api_client, "login", {**LOGIN, "email": email}).json()
