import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

ALLOWED_HOSTS = [
    h.strip() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()
]
if (
    not ALLOWED_HOSTS
    or "*" in ALLOWED_HOSTS
    or len(os.environ["SECRET_KEY"]) < 50
    or not os.environ["DB_PASSWORD"].strip()
    or os.environ["DB_PASSWORD"] == "local-only"
):
    raise ImproperlyConfigured(
        "Set production hosts, secret key and database credentials"
    )
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 300
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
