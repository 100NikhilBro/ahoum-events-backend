from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser, User
from django.db import IntegrityError, transaction
from django.db.models import F
from django.urls import path
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import UserProfile
from apps.accounts.permissions import IsFacilitator, IsSeeker, IsVerifiedUser
from apps.events.permissions import IsEventOwner
from config.urls import urlpatterns as real_routes

pytestmark = pytest.mark.django_db


class Probe(APIView):
    permission_classes = [IsSeeker]

    def get(self, request):
        return Response({"allowed": True})


class OwnerProbe(APIView):
    permission_classes = [IsEventOwner]

    def get(self, request):
        # Stand-in for Event until batch 05. Use real SQL to check list isolation.
        rows = UserProfile.objects.annotate(created_by_id=F("user_id"))
        return Response(
            list(
                IsEventOwner.owned_queryset(request, rows).values_list(
                    "email", flat=True
                )
            )
        )

    def check(self, request, pk):
        self.check_object_permissions(request, SimpleNamespace(created_by_id=pk))
        return Response(status=204)

    put = patch = delete = check


urlpatterns = [
    path("seek", Probe.as_view()),
    path("create", Probe.as_view(permission_classes=[IsFacilitator])),
    path("mine", OwnerProbe.as_view()),
    path("manage/<int:pk>", OwnerProbe.as_view()),
    *real_routes,
]


@pytest.fixture(autouse=True)
def routes(settings):
    settings.ROOT_URLCONF = __name__


@pytest.fixture
def account():
    def make(role="Seeker", name="alice"):
        user = User.objects.create_user(name, email=f"{name}@example.test")
        UserProfile.objects.create(
            user=user, email=user.email, role=role, verified=True
        )
        return user

    return make


def authorize(client, user, **claims):
    token = AccessToken.for_user(user)
    token.payload.update(claims)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")


def denied(response, status=403):
    assert response.status_code == status
    assert set(response.json()) == {"detail", "code"}
    if status == 403:
        assert response.json()["code"] == "permission_denied"
    else:
        assert response["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.parametrize("url", ["/auth/me", "/seek", "/create", "/mine"])
def test_anonymous(api_client, url):
    denied(api_client.get(url), 401)


@pytest.mark.parametrize(
    "role,allowed,blocked",
    [("Seeker", "/seek", "/create"), ("Facilitator", "/create", "/seek")],
)
def test_role_matrix(api_client, account, role, allowed, blocked):
    user = account(role)
    other = account(name="other")
    authorize(api_client, user)
    assert api_client.get(allowed).status_code == 200
    denied(api_client.get(blocked))
    response = api_client.get("/auth/me", {"user_id": other.pk, "email": other.email})
    assert response.json() == {"email": user.email, "role": role}


@pytest.mark.parametrize("method", ["post", "patch", "put", "delete"])
def test_no_self_promotion(api_client, account, method):
    user = account()
    authorize(api_client, user)
    assert (
        getattr(api_client, method)(
            "/auth/me", {"role": "Facilitator"}, format="json"
        ).status_code
        == 405
    )
    assert UserProfile.objects.get().role == "Seeker"


@pytest.mark.parametrize("role", ["", "Admin", "seeker", "Facilitator "])
def test_invalid_role(api_client, account, role):
    user = account()
    with (
        pytest.raises(IntegrityError, match="accounts_valid_role"),
        transaction.atomic(),
    ):
        UserProfile.objects.filter(user=user).update(role=role)
    # Exercise the permission independently even if a bad profile bypasses storage.
    user.profile.role = role
    api_client.force_authenticate(user=user)
    denied(api_client.get("/auth/me"))
    denied(api_client.get("/seek"))
    denied(api_client.get("/create"))


def test_current_profile_overrides_stale_claims(api_client, account):
    user = account()
    authorize(api_client, user, role="Facilitator", verified=True)
    denied(api_client.get("/create?role=Facilitator", HTTP_X_ROLE="Facilitator"))
    UserProfile.objects.update(role="Facilitator")
    assert api_client.get("/create").status_code == 200
    denied(api_client.get("/seek"))
    UserProfile.objects.update(verified=False)
    for url in ["/auth/me", "/create", "/mine"]:
        denied(api_client.get(url))
    UserProfile.objects.all().delete()
    denied(api_client.get("/auth/me"))


def test_disabled_deleted(api_client, account):
    user = account()
    authorize(api_client, user)
    User.objects.update(is_active=False)
    denied(api_client.get("/auth/me"), 401)
    User.objects.all().delete()
    denied(api_client.get("/auth/me"), 401)


def test_staff_no_bypass(api_client, account):
    user = account()
    User.objects.update(is_staff=True, is_superuser=True)
    authorize(api_client, user)
    denied(api_client.get("/create"))
    denied(api_client.get("/mine"))
    denied(api_client.delete(f"/manage/{user.pk}"))


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_owner_only(api_client, account, method):
    owner = account("Facilitator")
    stranger = account("Facilitator", "stranger")
    url = f"/manage/{owner.pk}"
    action = getattr(api_client, method)
    denied(action(url), 401)
    authorize(api_client, stranger)
    denied(action(url, {"created_by": stranger.pk}, format="json"))
    authorize(api_client, owner)
    assert action(url).status_code == 204


def test_list_isolation(api_client, account):
    owner = account("Facilitator")
    stranger = account("Facilitator", "stranger")
    authorize(api_client, owner)
    assert api_client.get("/mine", {"created_by": stranger.pk}).json() == [owner.email]


def test_direct_object_guards(account):
    user = account("Facilitator")
    request = SimpleNamespace(user=user)
    guard = IsEventOwner()
    assert IsVerifiedUser().has_object_permission(request, None, user)
    for obj in [None, object(), SimpleNamespace(created_by_id=None)]:
        assert not guard.has_object_permission(request, None, obj)
    for invalid in [
        AnonymousUser(),
        User(),
        User(is_active=False, pk=user.pk),
        account(name="other"),
    ]:
        req = SimpleNamespace(user=invalid)
        assert not guard.has_object_permission(
            req, None, SimpleNamespace(created_by_id=invalid.pk)
        )
        assert not guard.owned_queryset(req, UserProfile.objects.all()).exists()
