from datetime import timedelta
from datetime import timezone as tz
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import UserProfile
from apps.events.models import Event

pytestmark = pytest.mark.django_db


@pytest.fixture
def now():
    return timezone.now().replace(microsecond=0)


@pytest.fixture
def host():
    user = User.objects.create_user("host")
    UserProfile.objects.create(
        user=user, email="host@example.test", role="Facilitator", verified=True
    )
    return user


@pytest.fixture
def seeker(api_client):
    user = User.objects.create_user("guest")
    UserProfile.objects.create(
        user=user, email="guest@example.test", role="Seeker", verified=True
    )
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return api_client


@pytest.fixture
def make(host, now):
    def create(title, hour, **overrides):
        fields = dict(
            title=title,
            description="Practice",
            location="Delhi",
            language="Hindi",
            created_by=host,
            starts_at=now + timedelta(hours=hour),
            ends_at=now + timedelta(hours=hour + 1),
        )
        return Event(**{**fields, **overrides})

    return create


@pytest.fixture
def rows(make):
    return Event.objects.bulk_create(
        [
            make("Later yoga", 4, language="English"),
            make("Near", 1, description="Morning YOGA"),
            make("Away", 2, location="New Delhi"),
            make("Past", -6),
            make("Ongoing", -1, ends_at=make("x", 1).starts_at),
            make("Recent", -3),
            make("100%_योग", 2),
        ]
    )


def titles(client, **params):
    response = client.get("/events", params)
    assert response.status_code == 200, response.content
    return [row["title"] for row in response.json()["results"]]


def test_permissions(api_client, host, rows):
    assert api_client.get("/events").status_code == 401
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(host)}")
    assert len(titles(api_client)) == 7
    UserProfile.objects.filter(user=host).update(verified=False)
    assert api_client.get("/events").status_code == 403


def test_default_order(seeker, rows):
    assert titles(seeker) == [
        "Near",
        "Away",
        "100%_योग",
        "Later yoga",
        "Ongoing",
        "Recent",
        "Past",
    ]


def test_time_boundaries(seeker, make, now):
    Event.objects.bulk_create(
        [
            make("ended", -1),
            make("starting", 0),
            make("running", -2, ends_at=now + timedelta(seconds=1)),
        ]
    )
    with patch("apps.events.selectors.timezone.now", return_value=now):
        assert titles(seeker) == ["starting", "running", "ended"]


@pytest.mark.parametrize(
    "query,expected",
    [
        ({"q": " YoGa "}, ["Near", "Later yoga"]),
        ({"location": "delHi", "q": "away"}, []),
        ({"location": " new DELHI "}, ["Away"]),
        ({"language": "ENGLISH"}, ["Later yoga"]),
        ({"q": "%_"}, ["100%_योग"]),
        ({"q": "योग"}, ["100%_योग"]),
        ({"q": "Delhi"}, []),
        (
            {"ordering": "starts_at"},
            ["Past", "Recent", "Ongoing", "Near", "Away", "100%_योग", "Later yoga"],
        ),
        (
            {"ordering": "-starts_at"},
            ["Later yoga", "Away", "100%_योग", "Near", "Ongoing", "Recent", "Past"],
        ),
    ],
)
def test_filters(seeker, rows, query, expected):
    assert titles(seeker, **query) == expected


def test_combined_and_exclusive(seeker, rows, now):
    lower = rows[1].starts_at.astimezone(tz(timedelta(hours=5, minutes=30))).isoformat()
    upper = rows[0].starts_at.isoformat()
    assert titles(seeker, starts_after=lower, starts_before=upper) == [
        "Away",
        "100%_योग",
    ]
    assert titles(seeker, starts_after=lower) == ["Away", "100%_योग", "Later yoga"]
    assert titles(
        seeker,
        location="Delhi",
        language="Hindi",
        q="yoga",
        starts_after=now.isoformat(),
        starts_before=upper,
    ) == ["Near"]


@pytest.mark.parametrize(
    "params",
    [
        {"starts_after": "bad"},
        {"starts_before": "2025-02-29T12:00Z"},
        {"starts_before": "2025-02-01", "starts_after": "2025-02-02"},
        {
            "starts_before": "2025-01-01T00:00Z",
            "starts_after": "2025-01-01T01:00+01:00",
        },
        {"q": " "},
        {"q": ""},
        {"q": "x" * 201},
        {"location": "x" * 256},
        {"language": "x" * 65},
        {"ordering": "created_by__email"},
        {"q": ["one", "two"]},
        {"location__contains": "x"},
        {"page": ["1", "2"]},
        {"q": "a\x00b"},
    ],
)
def test_invalid_filters(seeker, params):
    response = seeker.get("/events", params)
    assert response.status_code == 400, response.content
    assert response.json()["code"] == "validation_error"


def test_empty(seeker):
    assert seeker.get("/events").json() == {
        "count": 0,
        "results": [],
        "next": None,
        "previous": None,
    }


@pytest.mark.parametrize("page", ["0", "-1", "abc", "2"])
def test_invalid_page(seeker, page):
    response = seeker.get("/events", {"page": page})
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_pagination_and_query_budget(seeker, make, django_assert_num_queries):
    events = Event.objects.bulk_create([make(f"Set {idx}", 1) for idx in range(101)])
    for size, expected in [(1, 1), (20, 20), (999, 100)]:
        # JWT user, profile, count, page. Creator IDs need no per-row queries.
        with django_assert_num_queries(4):
            response = seeker.get(
                "/events",
                {
                    "page_size": size,
                    "q": "Set",
                    "location": "Delhi",
                    "language": "Hindi",
                },
            )
        body = response.json()
        assert body["count"] == 101 and len(body["results"]) == expected
    query = parse_qs(urlsplit(body["next"]).query)
    assert (
        query["q"] == ["Set"]
        and query["page"] == ["2"]
        and query["location"] == ["Delhi"]
    )
    last = seeker.get(body["next"]).json()
    assert last["next"] is None and last["previous"]
    assert [r["id"] for r in body["results"] + last["results"]] == [
        row.pk for row in events
    ]


def test_schema(seeker):
    operation = seeker.get("/schema?format=json").json()["paths"]["/events"]["get"]
    names = {param["name"] for param in operation["parameters"]}
    assert {
        "location",
        "language",
        "q",
        "starts_after",
        "starts_before",
        "ordering",
        "page",
        "page_size",
    } <= names
