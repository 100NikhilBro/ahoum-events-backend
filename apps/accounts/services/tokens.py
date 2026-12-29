from django.contrib.auth.hashers import make_password
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from ..models import UserProfile


def pair(user):
    refresh = RefreshToken.for_user(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def login(email, password):
    profile = UserProfile.objects.select_related("user").filter(email=email).first()
    if not profile:
        make_password(password)
    if not profile or not profile.user.check_password(password):
        raise AuthenticationFailed("Invalid credentials.", code="invalid_credentials")
    if not profile.verified:
        raise PermissionDenied("Verify your email first.", code="email_unverified")
    if not profile.user.is_active:
        raise PermissionDenied("Account disabled.", code="account_disabled")
    return pair(profile.user)


@transaction.atomic
def consume(refresh, owner=None):
    try:
        token = RefreshToken(refresh)
        profile = (
            UserProfile.objects.select_related("user")
            .select_for_update()
            .get(user_id=token["user_id"], verified=True, user__is_active=True)
        )
        # Another request may have consumed the token while we waited for the lock.
        token.check_blacklist()
    except (TokenError, UserProfile.DoesNotExist, KeyError) as exc:
        raise AuthenticationFailed(
            "Invalid refresh token.", code="token_not_valid"
        ) from exc
    if owner is not None and owner.pk != profile.user_id:
        raise PermissionDenied("Token belongs to another account.", code="wrong_owner")
    token.blacklist()
    if owner is None:
        return pair(profile.user)
