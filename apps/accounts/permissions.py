from rest_framework.permissions import BasePermission

from .models import UserProfile


class IsVerifiedUser(BasePermission):
    """Use the current database profile, never role claims supplied by clients."""

    allowed_roles = UserProfile.Role.values
    message = "A verified account with the required role is needed."
    code = "permission_denied"

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated or not user.is_active or user.pk is None:
            return False
        profile = getattr(user, "profile", None)
        return bool(profile and profile.verified and profile.role in self.allowed_roles)

    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)


class IsSeeker(IsVerifiedUser):
    allowed_roles = (UserProfile.Role.SEEKER,)


class IsFacilitator(IsVerifiedUser):
    allowed_roles = (UserProfile.Role.FACILITATOR,)
