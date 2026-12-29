import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured
from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict

from .base import *  # noqa: F403

ALLOWED_HOSTS = [
    h.strip() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()
]
if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
if (
    not ALLOWED_HOSTS
    or any("*" in host or "/" in host for host in ALLOWED_HOSTS)
    or len(os.environ["SECRET_KEY"]) < 50
):
    raise ImproperlyConfigured("Set explicit hosts and a long SECRET_KEY")


def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"Set {name}")
    return value


def database(url):
    try:
        fields = conninfo_to_dict(url)
        return {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": fields["host"],
            "PORT": fields.get("port", "5432"),
            "NAME": fields["dbname"],
            "USER": fields["user"],
            "PASSWORD": fields["password"],
            "OPTIONS": {
                "connect_timeout": 8,
                "sslmode": "require" if fields["host"] != "db" else "prefer",
            },
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
        }
    except (KeyError, ProgrammingError):
        raise ImproperlyConfigured("Invalid PostgreSQL DATABASE_URL") from None


DATABASES = {"default": database(required("DATABASE_URL"))}
REDIS_URL = os.getenv("REDIS_URL", "").strip()
if REDIS_URL:
    endpoint = urlsplit(REDIS_URL)
    if endpoint.scheme != "rediss" or not endpoint.hostname or endpoint.query:
        raise ImproperlyConfigured(
            "Use a TLS rediss:// endpoint without query parameters or omit REDIS_URL"
        )
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "ahoum",
            "OPTIONS": {
                "socket_timeout": 3,
                "socket_connect_timeout": 3,
                "ssl_check_hostname": True,
            },
        }
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_BROKER_URL = "memory://"
CELERY_BEAT_SCHEDULE = {}
EMAIL_BACKEND = "apps.notifications.brevo.BrevoBackend"
if required("EMAIL_PROVIDER") != "brevo":
    raise ImproperlyConfigured("Expected EMAIL_PROVIDER=brevo")
BREVO_API_KEY = required("BREVO_API_KEY")
DEFAULT_FROM_EMAIL = required("DEFAULT_FROM_EMAIL")
DEFAULT_FROM_NAME = os.getenv("DEFAULT_FROM_NAME", "Ahoum Events")
CRON_SECRET = required("CRON_SECRET")
if len(CRON_SECRET) < 32 or CRON_SECRET == os.environ["SECRET_KEY"]:
    raise ImproperlyConfigured("Set a distinct CRON_SECRET of at least 32 characters")
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_REDIRECT_EXEMPT = [r"^health$"]
WSGI_APPLICATION = "config.wsgi.application"
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 300
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
