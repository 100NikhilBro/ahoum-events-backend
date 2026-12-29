from django.db.models import Case, Value, When
from django.utils import timezone

from .models import Enrollment


def seeker_enrollments(*, seeker, past):
    now = timezone.now()
    rows = Enrollment.objects.active().filter(seeker=seeker).select_related("event")
    if past:
        return (
            rows.filter(event__ends_at__lte=now)
            .annotate(event_state=Value("ended"))
            .order_by("-event__ends_at", "pk")
        )
    return (
        rows.filter(event__ends_at__gt=now)
        .annotate(
            event_state=Case(
                When(event__starts_at__lte=now, then=Value("ongoing")),
                default=Value("upcoming"),
            )
        )
        .order_by("event__starts_at", "pk")
    )
