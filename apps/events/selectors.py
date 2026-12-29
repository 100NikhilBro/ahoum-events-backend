from django.db.models import Case, Count, F, Q, When
from django.utils import timezone

from apps.enrollments.models import Enrollment

from .models import Event


def with_seat_counts(rows):
    return rows.annotate(
        total_enrollments=Count(
            "enrollments", filter=Q(enrollments__status=Enrollment.Status.ENROLLED)
        ),
        available_seats=F("capacity") - F("total_enrollments"),
    )


def discover_events(
    *,
    location=None,
    language=None,
    q=None,
    starts_after=None,
    starts_before=None,
    ordering="upcoming",
):
    rows = Event.objects.all()
    if location:
        rows = rows.filter(location__iexact=location)
    if language:
        rows = rows.filter(language__iexact=language)
    if q:
        rows = rows.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if starts_after:
        rows = rows.filter(starts_at__gt=starts_after)
    if starts_before:
        rows = rows.filter(starts_at__lt=starts_before)
    if ordering != "upcoming":
        return rows.order_by(ordering, "pk")

    now = timezone.now()
    # Nearest upcoming first, then ongoing, then most recently ended.
    group = Case(
        When(starts_at__gte=now, then=0), When(ends_at__gt=now, then=1), default=2
    )
    ended = Case(When(ends_at__lte=now, then=F("ends_at")))
    return rows.order_by(group, ended.desc(), "starts_at", "pk")
