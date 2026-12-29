import logging
from datetime import timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.template.loader import render_to_string
from django.utils import timezone

from apps.accounts.models import UserProfile
from apps.enrollments.models import Enrollment
from apps.events.models import Event

from .models import Delivery

logger = logging.getLogger(__name__)
HOUR = timedelta(hours=1)
MAX_ATTEMPTS = 4
Kind = Delivery.Kind


def due(kind, now):
    rows = Enrollment.objects.active().filter(
        seeker__is_active=True,
        seeker__profile__verified=True,
        seeker__profile__role=UserProfile.Role.SEEKER,
    )
    if kind == Kind.FOLLOW_UP:
        anchor = "created_at"
        rows = rows.filter(created_at__lte=now - HOUR)
    elif kind == Kind.REMINDER:
        anchor = "event__starts_at"
        rows = rows.filter(
            event__starts_at__gt=now,
            event__starts_at__lte=now + HOUR,
            created_at__lte=F("event__starts_at") - HOUR,
        )
    else:
        raise ValueError("Unknown delivery kind")
    blocked = Delivery.objects.filter(
        enrollment_id=OuterRef("pk"), kind=kind, anchor=OuterRef(anchor)
    ).filter(
        Q(sent_at__isnull=False) | Q(attempts__gte=MAX_ATTEMPTS) | Q(retry_at__gt=now)
    )
    return rows.filter(~Exists(blocked))


def send_notification(booking, kind):
    subject = (
        "Your enrollment follow-up" if kind == Kind.FOLLOW_UP else "Event reminder"
    )
    body = render_to_string(f"emails/{kind}.txt", {"event": booking.event})
    return send_mail(subject, body, None, [booking.seeker.profile.email])


@transaction.atomic
def deliver(enrollment_id, kind):
    # Lock the event first, matching the enrollment and cancellation services.
    event = (
        Event.objects.select_for_update(of=("self",))
        .filter(enrollments__pk=enrollment_id)
        .first()
    )
    if event is None:
        return
    now = timezone.now()
    booking = (
        due(kind, now)
        .select_related("seeker__profile")
        .filter(pk=enrollment_id)
        .first()
    )
    if booking is None:
        return
    booking.event = event
    anchor = booking.created_at if kind == Kind.FOLLOW_UP else event.starts_at
    delivery, _ = Delivery.objects.get_or_create(
        enrollment=booking, kind=kind, anchor=anchor
    )
    delivery.attempts += 1
    delivery.retry_at = None
    try:
        if not send_notification(booking, kind):
            raise OSError("No message accepted")
    except OSError:
        if delivery.attempts < MAX_ATTEMPTS:
            delivery.retry_at = now + timedelta(minutes=2 ** (delivery.attempts - 1))
        logger.error(
            "Email failed delivery=%s attempt=%s retry_at=%s",
            delivery.pk,
            delivery.attempts,
            delivery.retry_at,
        )
    else:
        delivery.sent_at = timezone.now()
    delivery.save()
