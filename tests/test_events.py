from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, connections, transaction
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import UserProfile
from apps.events.models import Event
from apps.events.permissions import IsEventOwner

pytestmark = pytest.mark.django_db


@pytest.fixture
def actor():
    def make(name="owner", role="Facilitator"):
        user = User.objects.create_user(name, email=f"{name}@example.test")
        UserProfile.objects.create(
            user=user, email=user.email, role=role, verified=True
        )
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
        return user, client

    return make


@pytest.fixture
def owner(actor):
    return actor()


@pytest.fixture
def data():
    start = (timezone.now() + timedelta(days=3)).replace(microsecond=0)
    return dict(
        title="Morning session",
        description="Outdoor yoga",
        language="Hindi",
        location="Delhi",
        starts_at=start.isoformat(),
        ends_at=(start + timedelta(hours=2)).isoformat(),
        capacity=10,
    )


@pytest.fixture
def event(owner, data):
    user, client = owner
    response = client.post("/events", data, format="json")
    assert response.status_code == 201, response.content
    return Event.objects.get(pk=response.json()["id"], created_by=user)


def url(event):
    return f"/events/{event.pk}"


def error(response, status=400):
    assert response.status_code == status, response.content
    assert set(response.json()) == {"detail", "code"}


def test_lifecycle(owner, event, data):
    user, client = owner
    path = url(event)
    body = client.get(path).json()
    assert set(body) == set(data) | {"id", "created_by", "created_at", "updated_at"}
    assert body["created_by"] == user.pk and body["capacity"] == 10
    response = client.patch(path, {"location": "Mumbai"}, format="json")
    assert response.status_code == 200
    assert response.json()["capacity"] == 10
    old = event.updated_at
    event.refresh_from_db()
    assert event.updated_at > old and event.location == "Mumbai"
    error(client.put(path, {"title": "Incomplete"}, format="json"))
    del data["capacity"]
    response = client.put(path, data, format="json")
    assert response.status_code == 200
    assert (
        response.json()["location"] == "Delhi" and response.json()["capacity"] is None
    )
    assert response.json()["created_at"] == body["created_at"]
    assert client.delete(path).status_code == 204
    assert not Event.objects.exists()
    for method in ("get", "put", "patch", "delete"):
        error(getattr(client, method)(path), 404)


@pytest.mark.parametrize("role", ["Seeker", "Facilitator"])
def test_read_only_for_non_owner(actor, event, role, data):
    user, client = actor("visitor", role)
    assert client.get(url(event)).status_code == 200
    if role == "Seeker":
        error(client.post("/events", data, format="json"), 403)
    for method in ("put", "patch", "delete"):
        error(
            getattr(client, method)(
                url(event),
                {**data, "created_by": user.pk, "title": "Hijacked"},
                format="json",
            ),
            403,
        )
    original = event.created_by_id
    event.refresh_from_db()
    assert event.created_by_id == original and event.title == data["title"]


@pytest.mark.parametrize("method", ["get", "put", "patch", "delete", "post"])
def test_unauthenticated(api_client, event, method):
    path = "/events" if method == "post" else url(event)
    error(getattr(api_client, method)(path), 401)


def test_revocation(owner, event, data):
    user, client = owner
    UserProfile.objects.filter(user=user).update(role="Seeker")
    error(client.delete(url(event)), 403)
    UserProfile.objects.filter(user=user).update(verified=False)
    error(client.get(url(event)), 403)
    error(client.post("/events", data, format="json"), 403)


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "  "),
        ("description", ""),
        ("language", None),
        ("location", ""),
        ("title", "x" * 201),
        ("language", "x" * 65),
        ("location", "x" * 256),
        ("starts_at", "not a date"),
        ("ends_at", "2026-02-30T12:00:00Z"),
        ("starts_at", "2001-01-01T10:00:00Z"),
        ("ends_at", None),
        ("capacity", -1),
        ("capacity", 0),
        ("capacity", 1.2),
        ("capacity", True),
        ("capacity", 2147483648),
        ("created_by", 1),
        ("created_by_id", 1),
        ("id", 5),
        ("updated_at", "bad"),
        ("unknown", "value"),
    ],
)
def test_invalid_create(owner, data, field, value):
    _, client = owner
    error(client.post("/events", {**data, field: value}, format="json"))
    assert not Event.objects.exists()


@pytest.mark.parametrize("capacity", [None, 1, 2147483647])
def test_capacity(owner, data, capacity):
    response = owner[1].post("/events", {**data, "capacity": capacity}, format="json")
    assert response.status_code == 201
    assert Event.objects.get().capacity == capacity


def test_timezone_and_omitted_capacity(owner, data):
    del data["capacity"]
    year = timezone.now().year + 1
    data.update(
        starts_at=f"{year}-01-01T00:30:00+05:30", ends_at=f"{year - 1}-12-31T20:00:00Z"
    )
    response = owner[1].post("/events", data, format="json")
    assert response.status_code == 201
    assert response.json()["starts_at"] == f"{year - 1}-12-31T19:00:00Z"
    assert response.json()["capacity"] is None


def test_patch_validation(owner, event, data):
    for payload in [
        {},
        {"created_by": 999},
        {"ends_at": data["starts_at"]},
        {"starts_at": data["ends_at"]},
        {"capacity": 0},
        {"starts_at": "2000-01-01T00:00:00Z"},
    ]:
        error(owner[1].patch(url(event), payload, format="json"))
    assert Event.objects.get().updated_at == event.updated_at
    response = owner[1].patch(url(event), {"capacity": None}, format="json")
    assert response.status_code == 200 and response.json()["capacity"] is None


@pytest.mark.parametrize("minutes", [0, -1])
def test_invalid_duration(owner, data, minutes):
    data["ends_at"] = (
        (timezone.now() + timedelta(days=3, minutes=minutes))
        .replace(microsecond=0)
        .isoformat()
        if minutes
        else data["starts_at"]
    )
    error(owner[1].post("/events", data, format="json"))


def test_owned_queryset(event, owner, actor, data):
    other, client = actor("second")
    second = client.post("/events", data, format="json").json()["id"]
    seeker, _ = actor("seeker", "Seeker")
    for user, expected in [(owner[0], [event.pk]), (other, [second]), (seeker, [])]:
        rows = IsEventOwner.owned_queryset(
            SimpleNamespace(user=user), Event.objects.all()
        )
        assert list(rows.values_list("id", flat=True)) == expected


@pytest.mark.parametrize(
    "value",
    ["2099-01-01T00:30:00+25:00", "2099-02-29T10:30:00Z", "9999-12-31T23:59:59-10:00"],
)
def test_invalid_offsets_and_dates(owner, data, value):
    error(owner[1].post("/events", {**data, "ends_at": value}, format="json"))


def test_database_guards(event):
    for change in [{"capacity": 0}, {"capacity": -1}, {"ends_at": event.starts_at}]:
        with pytest.raises(IntegrityError), transaction.atomic():
            Event.objects.update(**change)
    with connections["default"].cursor() as cursor:
        constraints = connections["default"].introspection.get_constraints(
            cursor, Event._meta.db_table
        )
    for name in ("starts_at", "language", "location", "created_by_id"):
        assert any(c["index"] and c["columns"] == [name] for c in constraints.values())


@pytest.mark.django_db(transaction=True)
def test_competing_partial_updates(event):
    # Both edits are valid in isolation but together would invert the interval.
    token = str(AccessToken.for_user(event.created_by))
    barrier = Barrier(2)

    def change(payload):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        try:
            barrier.wait(timeout=5)
            return client.patch(url(event), payload, format="json").status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = pool.map(
            change,
            [
                {"starts_at": (event.starts_at + timedelta(minutes=90)).isoformat()},
                {"ends_at": (event.starts_at + timedelta(minutes=30)).isoformat()},
            ],
        )
    assert sorted(statuses) == [200, 400]
    event.refresh_from_db()
    assert event.starts_at < event.ends_at
