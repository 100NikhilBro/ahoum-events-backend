from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound

from apps.events.models import Event

from .models import Enrollment


class EnrollmentConflict(APIException):
    status_code = 409


def _lock_open_event(event_id):
    # Serialize capacity checks, bookings, cancellations and event edits per event.
    try:
        event = Event.objects.select_for_update().get(pk=event_id)
    except Event.DoesNotExist as exc:
        raise NotFound("Event not found.", code="event_not_found") from exc
    if event.ends_at <= timezone.now():
        raise EnrollmentConflict("This event has ended.", code="event_ended")
    return event


@transaction.atomic
def enroll(*, event_id, seeker):
    event = _lock_open_event(event_id)
    active = event.enrollments.active()
    if active.filter(seeker=seeker).exists():
        raise EnrollmentConflict("Already enrolled.", code="already_enrolled")
    if event.capacity is not None and active.count() >= event.capacity:
        raise EnrollmentConflict("No seats available.", code="event_full")
    return Enrollment.objects.create(event=event, seeker=seeker)


@transaction.atomic
def cancel(*, event_id, seeker):
    event = _lock_open_event(event_id)
    try:
        booking = event.enrollments.active().get(seeker=seeker)
    except Enrollment.DoesNotExist as exc:
        raise NotFound("No active enrollment.", code="not_enrolled") from exc
    booking.status = Enrollment.Status.CANCELED
    booking.save(update_fields=["status", "updated_at"])
    return booking
