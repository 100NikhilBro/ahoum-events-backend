from unittest.mock import patch

import pytest
from django.db import OperationalError, connection
from redis import ConnectionError


@pytest.mark.django_db
def test_live_dependencies(client):
    assert connection.vendor == "postgresql"
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "target,error",
    [
        ("core.health.connection.cursor", OperationalError),
        ("core.health.broker.ping", ConnectionError),
    ],
)
def test_outage_hides_internal_errors(client, target, error):
    with patch(target, side_effect=error("private details")):
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Service unavailable", "code": "unavailable"}


def test_health_read_only(client):
    assert client.post("/health").status_code == 405
