from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, connections, transaction
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import UserProfile
from apps.enrollments.models import Enrollment
from apps.events.models import Event

pytestmark = pytest.mark.django_db
BOOK = "enroll"
CANCEL = "cancel-enrollment"


def account(name, role="Seeker"):
    user = User.objects.create_user(name)
    UserProfile.objects.create(
        user=user, role=role, email=f"{name}@example.test", verified=True
    )
    return user


def client(user):
    api = APIClient()
    if user:
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return api


@pytest.fixture
def seeker():
    return account("alice")


@pytest.fixture
def event():
    start = timezone.now() + timedelta(days=2)
    return Event.objects.create(
        title="Yoga",
        description="Practice",
        language="Hindi",
        location="Delhi",
        capacity=1,
        created_by=account("host", "Facilitator"),
        starts_at=start,
        ends_at=start + timedelta(hours=1),
    )


def send(user, event, action=BOOK, status=201, code=None, payload=None):
    response = client(user).post(f"/events/{event.pk}/{action}", payload, format="json")
    assert response.status_code == status, response.content
    body = response.json()
    if code:
        assert set(body) == {"detail", "code"} and body["code"] == code
    return body


def test_lifecycle(event, seeker):
    first = send(seeker, event)
    assert (
        first["status"] == "enrolled"
        and first["event"] == event.pk
        and first["seeker"] == seeker.pk
    )
    send(seeker, event, status=409, code="already_enrolled")
    other = account("other")
    send(other, event, status=409, code="event_full")
    send(other, event, CANCEL, 404, "not_enrolled")
    canceled = send(seeker, event, CANCEL, 200)
    assert canceled["id"] == first["id"] and canceled["status"] == "canceled"
    send(seeker, event, CANCEL, 404, "not_enrolled")
    send(other, event)
    send(seeker, event, status=409, code="event_full")
    send(other, event, CANCEL, 200)
    again = send(seeker, event)
    assert again["id"] != first["id"]
    assert event.enrollments.count() == 3 and event.enrollments.active().count() == 1


@pytest.mark.parametrize("action", [BOOK, CANCEL])
def test_access(event, seeker, action):
    send(None, event, action, 401, "not_authenticated")
    send(event.created_by, event, action, 403, "permission_denied")
    UserProfile.objects.filter(user=seeker).update(verified=False)
    send(seeker, event, action, 403, "permission_denied")
    assert not Enrollment.objects.exists()


@pytest.mark.parametrize("action", [BOOK, CANCEL])
@pytest.mark.parametrize(
    "payload", [{"seeker": 99}, {"status": "enrolled"}, {"event": 9}, ["x"]]
)
def test_reject_spoofing(event, seeker, action, payload):
    send(seeker, event, action, 400, "validation_error", payload)
    assert not Enrollment.objects.exists()


@pytest.mark.parametrize("action", [BOOK, CANCEL])
def test_missing(event, seeker, action):
    event.pk += 99999
    send(seeker, event, action, 404, "event_not_found")


@pytest.mark.parametrize("action", [BOOK, CANCEL])
@pytest.mark.parametrize("seconds", [0, -1])
def test_ended(event, seeker, action, seconds):
    if action == CANCEL:
        send(seeker, event)
    now = timezone.now()
    Event.objects.update(
        starts_at=now - timedelta(hours=1), ends_at=now + timedelta(seconds=seconds)
    )
    with patch("apps.enrollments.services.timezone.now", return_value=now):
        send(seeker, event, action, 409, "event_ended")
    assert event.enrollments.active().exists() == (action == CANCEL)


def test_ongoing(event, seeker):
    Event.objects.update(starts_at=timezone.now() - timedelta(minutes=1))
    send(seeker, event)
    send(seeker, event, CANCEL, 200)


def test_database_constraints(event, seeker):
    Enrollment.objects.create(event=event, seeker=seeker)
    for status in ["enrolled", "unknown", "ENROLLED"]:
        with pytest.raises(IntegrityError), transaction.atomic():
            Enrollment.objects.create(event=event, seeker=seeker, status=status)
    Enrollment.objects.create(event=event, seeker=seeker, status="canceled")
    assert event.enrollments.active().count() == 1


@pytest.mark.parametrize("method", ["patch", "put"])
def test_capacity_changes(event, seeker, method):
    Event.objects.update(capacity=None)
    send(seeker, event)
    other = account("other")
    send(other, event)
    edit = getattr(client(event.created_by), method)
    path = f"/events/{event.pk}"
    data = {"capacity": 1}
    if method == "put":
        data.update(
            {
                key: getattr(event, key)
                for key in [
                    "title",
                    "language",
                    "description",
                    "location",
                    "starts_at",
                    "ends_at",
                ]
            }
        )
    response = edit(path, data, format="json")
    assert (
        response.status_code == 400
        and response.json()["code"] == "capacity_below_enrollments"
    )
    event.refresh_from_db()
    assert event.capacity is None
    assert edit(path, {**data, "capacity": 2}, format="json").status_code == 200
    send(other, event, CANCEL, 200)
    assert edit(path, data, format="json").status_code == 200
    send(other, event, status=409, code="event_full")
    assert edit(path, {**data, "capacity": None}, format="json").status_code == 200
    send(other, event)


def test_event_isolation_and_delete(event, seeker):
    send(seeker, event)
    original = event.pk
    event.pk = None
    event.save()
    send(seeker, event)
    assert client(event.created_by).delete(f"/events/{original}").status_code == 204
    assert Enrollment.objects.get().event_id == event.pk


def race(*requests):
    barrier = Barrier(len(requests))

    def run(request):
        try:
            barrier.wait(timeout=10)
            return request().status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        return list(pool.map(run, requests))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("same_user", [True, False])
def test_concurrent_bookings(event, seeker, same_user):
    if same_user:
        Event.objects.update(capacity=None)
    clients = [client(seeker if same_user else account(f"s{i}")) for i in range(4)]
    results = race(
        *(lambda api=api: api.post(f"/events/{event.pk}/enroll") for api in clients)
    )
    assert sorted(results) == [201, 409, 409, 409]
    assert event.enrollments.active().count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_capacity_edit(event, seeker):
    Event.objects.update(capacity=2)
    send(seeker, event)
    api = client(account("second"))
    owner = client(event.created_by)
    path = f"/events/{event.pk}"
    responses = race(
        lambda: api.post(path + "/enroll"),
        lambda: owner.patch(path, {"capacity": 1}, format="json"),
    )
    assert responses in ([201, 400], [409, 200])
    event.refresh_from_db()
    assert event.enrollments.active().count() == event.capacity


@pytest.mark.django_db(transaction=True)
def test_double_cancel(event, seeker):
    send(seeker, event)
    path = f"/events/{event.pk}/cancel-enrollment"
    a, b = client(seeker), client(seeker)
    assert sorted(race(lambda: a.post(path), lambda: b.post(path))) == [200, 404]
    assert not event.enrollments.active().exists()


def test_schema(api_client):
    paths = api_client.get("/schema?format=json").json()["paths"]
    for action, status in [(BOOK, "201"), (CANCEL, "200")]:
        operation = paths[f"/events/{{id}}/{action}"]["post"]
        assert status in operation["responses"] and "requestBody" not in operation
