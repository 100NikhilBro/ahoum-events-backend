from apps.accounts.permissions import IsFacilitator


class IsEventOwner(IsFacilitator):
    """For creator-only actions, including private event listings."""

    def has_object_permission(self, request, view, obj):
        return (
            self.has_permission(request, view)
            and getattr(obj, "created_by_id", None) == request.user.pk
        )

    @classmethod
    def owned_queryset(cls, request, queryset):
        # DRF doesn't invoke object permissions for list results.
        if not cls().has_permission(request, None):
            return queryset.none()
        return queryset.filter(created_by_id=request.user.pk)
