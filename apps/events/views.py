from django.db import transaction
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.generics import (
    ListAPIView,
    ListCreateAPIView,
    RetrieveUpdateDestroyAPIView,
)
from rest_framework.permissions import SAFE_METHODS

from apps.accounts.permissions import IsFacilitator, IsVerifiedUser

from .filters import EventQuery
from .models import Event
from .permissions import IsEventOwner
from .selectors import discover_events, with_seat_counts
from .serializers import EventSerializer, OwnedEventSerializer


class MyEvents(ListAPIView):
    """List your events with active enrollment counts and remaining seats."""

    serializer_class = OwnedEventSerializer
    permission_classes = [IsEventOwner]
    queryset = Event.objects.none()

    def get_queryset(self):
        owned = IsEventOwner.owned_queryset(self.request, discover_events())
        return with_seat_counts(owned)


@extend_schema_view(
    get=extend_schema(parameters=[EventQuery], summary="Search events, upcoming first")
)
class EventCollection(ListCreateAPIView):
    serializer_class = EventSerializer

    def get_permissions(self):
        return [
            IsVerifiedUser() if self.request.method in SAFE_METHODS else IsFacilitator()
        ]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Event.objects.none()
        filters = EventQuery(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return discover_events(**filters.validated_data)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class EventDetail(RetrieveUpdateDestroyAPIView):
    serializer_class = EventSerializer
    queryset = Event.objects.all()

    def get_permissions(self):
        return [
            IsVerifiedUser() if self.request.method in SAFE_METHODS else IsEventOwner()
        ]

    def get_queryset(self):
        rows = super().get_queryset()
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return rows.select_for_update()
        return rows

    # Lock before reading existing values for cross-field PATCH validation.
    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)
