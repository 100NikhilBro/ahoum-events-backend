from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.db import connections
from django.utils import timezone

from apps.accounts.models import UserProfile
from apps.enrollments.models import Enrollment
from apps.events.models import Event
from apps.notifications.models import Delivery
from apps.notifications.services import deliver, due
from apps.notifications.tasks import dispatch_due, send_due

pytestmark = pytest.mark.django_db
FOLLOW = Delivery.Kind.FOLLOW_UP
REMIND = Delivery.Kind.REMINDER
HOUR = timedelta(hours=1)
TICK = timedelta(microseconds=1)


@pytest.fixture
def now():
    return timezone.now()


@pytest.fixture
def booking(now):
    guest = User.objects.create_user("guest")
    UserProfile.objects.create(
        user=guest, email="guest@example.test", verified=True, role="Seeker"
    )
    event = Event.objects.create(
        created_by=User.objects.create_user("host"),
        title="Yoga & focus",
        location="Delhi",
        language="Hindi",
        starts_at=now + HOUR,
        ends_at=now + 2 * HOUR,
    )
    row = Enrollment.objects.create(event=event, seeker=guest)
    Enrollment.objects.filter(pk=row.pk).update(created_at=now - HOUR)
    return row


def scan(when):
    with patch("apps.notifications.services.timezone.now", return_value=when):
        dispatch_due()


def test_boundaries_and_repeat(booking, now, mailoutbox):
    scan(now - TICK)
    assert not mailoutbox
    scan(now)
    scan(now + TICK)
    assert sorted(m.subject for m in mailoutbox) == [
        "Event reminder",
        "Your enrollment follow-up",
    ]
    for message in mailoutbox:
        assert message.to == ["guest@example.test"]
        assert (
            "Yoga & focus" in message.body
            and "Delhi" in message.body
            and "UTC" in message.body
        )
    assert Delivery.objects.filter(attempts=1, sent_at=now).count() == 2


@pytest.mark.parametrize(
    "state", ["deleted", "canceled", "disabled", "unverified", "wrong_role"]
)
def test_stale_tasks(booking, state, mailoutbox):
    if state == "deleted":
        booking.event.delete()
    elif state == "canceled":
        Enrollment.objects.update(status="canceled")
    elif state == "disabled":
        User.objects.filter(pk=booking.seeker_id).update(is_active=False)
    elif state == "unverified":
        UserProfile.objects.update(verified=False)
    else:
        UserProfile.objects.update(role="Facilitator")
    for kind in [FOLLOW, REMIND]:
        send_due(booking.pk, kind)
    assert not mailoutbox and not Delivery.objects.exists()


@pytest.mark.parametrize("offset", [HOUR, HOUR + TICK, 3 * HOUR])
def test_late_scan(booking, now, offset, mailoutbox):
    scan(now + offset)
    assert [m.subject for m in mailoutbox] == ["Your enrollment follow-up"]


def test_late_signup(booking, now, mailoutbox):
    Enrollment.objects.update(created_at=now + TICK)
    scan(now + TICK)
    assert not mailoutbox
    scan(now + HOUR + TICK)
    assert [m.subject for m in mailoutbox] == ["Your enrollment follow-up"]


def test_reschedule(booking, now, mailoutbox):
    scan(now)
    Event.objects.update(
        starts_at=now + 3 * HOUR, ends_at=now + 4 * HOUR, title="Changed"
    )
    send_due(booking.pk, REMIND)
    assert len(mailoutbox) == 2
    scan(now + 2 * HOUR)
    scan(now + 2 * HOUR + TICK)
    assert len(mailoutbox) == 3
    assert "Changed" in mailoutbox[-1].body


def test_rebooking(booking, now, mailoutbox):
    Enrollment.objects.update(status="canceled")
    fresh = Enrollment.objects.create(seeker=booking.seeker, event=booking.event)
    scan(now + 2 * HOUR)
    assert len(mailoutbox) == 1 and Delivery.objects.get().enrollment_id == fresh.pk


def test_retry_and_recovery(booking, now, mailoutbox):
    with patch("apps.notifications.services.send_mail", side_effect=TimeoutError):
        deliver(booking.pk, FOLLOW)
    row = Delivery.objects.get()
    assert row.attempts == 1 and row.sent_at is None
    with patch(
        "apps.notifications.services.timezone.now", return_value=row.retry_at - TICK
    ):
        deliver(booking.pk, FOLLOW)
    assert not mailoutbox
    with patch("apps.notifications.services.timezone.now", return_value=row.retry_at):
        deliver(booking.pk, FOLLOW)
    row.refresh_from_db()
    assert (
        row.attempts == 2 and row.sent_at and not row.retry_at and len(mailoutbox) == 1
    )


def test_bounded_retries(booking, now):
    with patch("apps.notifications.services.send_mail", return_value=0) as smtp:
        for minute in [0, 1, 2, 3, 6, 7, 20]:
            with patch(
                "apps.notifications.services.timezone.now",
                return_value=now + timedelta(minutes=minute),
            ):
                deliver(booking.pk, REMIND)
    assert smtp.call_count == 4
    row = Delivery.objects.get()
    assert row.attempts == 4 and row.retry_at is None and row.sent_at is None


def test_cancel_during_backoff(booking, now, mailoutbox):
    with patch("apps.notifications.services.send_mail", return_value=0):
        deliver(booking.pk, REMIND)
    Enrollment.objects.update(status="canceled")
    scan(now + timedelta(minutes=10))
    assert not mailoutbox


def test_unknown_kind(now):
    with pytest.raises(ValueError):
        due("unknown", now)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", [FOLLOW, REMIND])
def test_duplicate_workers(booking, kind, mailoutbox):
    barrier = Barrier(3)

    def run(_):
        try:
            barrier.wait(timeout=10)
            deliver(booking.pk, kind)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(run, range(3)))
    assert len(mailoutbox) == Delivery.objects.count() == 1
