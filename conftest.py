import pytest
from django.core.cache import cache
from rest_framework.test import APIClient


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture(autouse=True)
def reset_throttle_cache(settings):
    if settings.CACHES["default"]["BACKEND"].endswith("LocMemCache"):
        cache.clear()
