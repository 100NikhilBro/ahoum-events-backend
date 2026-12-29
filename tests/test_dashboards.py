from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import UserProfile
from apps.enrollments.models import Enrollment
from apps.events.models import Event

pytestmark = pytest.mark.django_db
PAST = "/enrollments/past"
NEXT = "/enrollments/upcoming"
MINE = "/events/mine"
PATHS = [PAST, NEXT, MINE]


def account(name, role="Seeker"):
    user = User.objects.create_user(name)
    UserProfile.objects.create(
        user=user, role=role, email=f"{name}@example.test", verified=True
    )
    return user


def auth(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def host():
    return account("host", "Facilitator")


@pytest.fixture
def guest():
    return account("guest")


@pytest.fixture
def now():
    return timezone.now()


@pytest.fixture
def make(host, now):
    def create(title="Yoga", start=1, end=2, capacity=3, owner=None):
        return Event.objects.create(
            title=title,
            location="Delhi",
            language="Hindi",
            description="Practice",
            created_by=owner or host,
            capacity=capacity,
            starts_at=now + timedelta(hours=start),
            ends_at=now + timedelta(hours=end),
        )

    return create


def book(event, user, status="enrolled"):
    return Enrollment.objects.create(event=event, seeker=user, status=status)


def page(client, path, **params):
    response = client.get(path, params)
    assert response.status_code == 200, response.content
    body = response.json()
    assert set(body) == {"results", "count", "next", "previous"}
    return body


@pytest.mark.parametrize("path", PATHS)
def test_auth_and_empty(path, api_client, host, guest):
    assert api_client.get(path).status_code == 401
    user, wrong = (host, guest) if path == MINE else (guest, host)
    assert auth(wrong).get(path).status_code == 403
    client = auth(user)
    assert page(client, path) == {
        "results": [],
        "count": 0,
        "next": None,
        "previous": None,
    }
    assert client.post(path).status_code == 405
    assert client.get(path, {"page": 2}).status_code == 404
    UserProfile.objects.filter(user=user).update(verified=False)
    assert client.get(path).status_code == 403


def test_boundary_and_order(guest, make, now):
    for title, start, end in [
        ("old", -5, -3),
        ("future", 3, 4),
        ("ended", -2, 0),
        ("starting", 0, 1),
        ("running", -1, 2),
        ("soon", 1, 2),
    ]:
        book(make(title, start, end), guest)
    with patch("apps.enrollments.selectors.timezone.now", return_value=now):
        client = auth(guest)
        past = page(client, PAST)["results"]
        upcoming = page(client, NEXT)["results"]
    assert [(r["event"]["title"], r["event_state"]) for r in past] == [
        ("ended", "ended"),
        ("old", "ended"),
    ]
    assert [(r["event"]["title"], r["event_state"]) for r in upcoming] == [
        ("running", "ongoing"),
        ("starting", "ongoing"),
        ("soon", "upcoming"),
        ("future", "upcoming"),
    ]
    assert len({r["id"] for r in past + upcoming}) == 6


@pytest.mark.parametrize("path", [PAST, NEXT])
def test_private_rows(path, guest, make):
    other = account("other")

    def event():
        return make(start=-4, end=-2) if path == PAST else make()

    own = book(event(), guest)
    book(own.event, other)
    book(event(), other)
    book(event(), guest, "canceled")
    body = page(auth(guest), path, seeker=other.pk, user_id=other.pk)
    assert body["count"] == 1
    (row,) = body["results"]
    assert row["id"] == own.pk and row["seeker"] == guest.pk
    assert row["event"]["id"] == own.event_id
    assert "total_enrollments" not in row["event"]
    own.event.delete()
    assert page(auth(guest), path)["count"] == 0


def test_owner_counts(host, guest, make):
    other = account("other", "Facilitator")
    book(make("hidden", owner=other), guest)
    empty = make("empty")
    full = make("full", capacity=1)
    book(full, guest)
    unlimited = make("unlimited", capacity=None)
    book(unlimited, guest)
    old = make("ended", -3, -1)
    book(old, guest, "canceled")
    book(old, guest)
    book(old, account("second"))
    result = page(auth(host), MINE, created_by=other.pk)
    assert result["count"] == 4
    assert [
        (r["id"], r["total_enrollments"], r["available_seats"])
        for r in result["results"]
    ] == [(empty.pk, 0, 3), (full.pk, 1, 0), (unlimited.pk, 1, None), (old.pk, 2, 1)]
    assert all(
        r["created_by"] == host.pk and "seeker" not in r for r in result["results"]
    )


def test_live_changes(host, guest, make):
    event = make(capacity=1)
    facilitator = auth(host)
    seeker = auth(guest)
    url = f"/events/{event.pk}"
    for action, expected, status in [
        ("enroll", 1, 201),
        ("cancel-enrollment", 0, 200),
        ("enroll", 1, 201),
    ]:
        assert seeker.post(f"{url}/{action}").status_code == status
        assert page(seeker, NEXT)["count"] == expected
        (row,) = page(facilitator, MINE)["results"]
        assert (row["total_enrollments"], row["available_seats"]) == (
            expected,
            1 - expected,
        )
    assert facilitator.patch(url, {"capacity": 5}, format="json").status_code == 200
    assert page(facilitator, MINE)["results"][0]["available_seats"] == 4


@pytest.mark.parametrize("path", PATHS)
def test_stable_pages_and_query_count(
    path, host, guest, make, django_assert_num_queries
):
    events = [make(str(i), -3, -1) if path == PAST else make(str(i)) for i in range(25)]
    bookings = Enrollment.objects.bulk_create(
        [Enrollment(seeker=guest, event=e) for e in events]
    )
    client = auth(host if path == MINE else guest)
    for size in (1, 20):
        with django_assert_num_queries(4):
            first = page(client, path, page_size=size)
        assert len(first["results"]) == size and first["count"] == 25
    last = page(client, first["next"])
    assert last["previous"] and not last["next"]
    expected = events if path == MINE else bookings
    assert [r["id"] for r in first["results"] + last["results"]] == [
        obj.pk for obj in expected
    ]


def test_rescheduled_event_uses_current_times(host, guest, make, now):
    event = make()
    booking = book(event, guest)
    client = auth(guest)
    assert page(client, NEXT)["count"] == 1
    start = now + timedelta(days=3)
    changed = auth(host).patch(
        f"/events/{event.pk}",
        {
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=1)).isoformat(),
        },
        format="json",
    )
    assert changed.status_code == 200
    with patch(
        "apps.enrollments.selectors.timezone.now", return_value=now + timedelta(days=1)
    ):
        assert page(client, PAST)["count"] == 0
        (row,) = page(client, NEXT)["results"]
        assert (
            row["id"] == booking.pk
            and row["event"]["starts_at"] == changed.json()["starts_at"]
        )


def test_documentation(api_client):
    paths = api_client.get("/schema?format=json").json()["paths"]
    for path in PATHS:
        operation = paths[path]["get"]
        assert "200" in operation["responses"]
        assert {"page", "page_size"} <= {p["name"] for p in operation["parameters"]}
