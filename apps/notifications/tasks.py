from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from .models import Delivery
from .services import deliver, due


@shared_task
def send_due(enrollment_id, kind):
    deliver(enrollment_id, kind)


@shared_task
def dispatch_due():
    now = timezone.now()
    for kind in Delivery.Kind.values:
        ids = due(kind, now).order_by("pk").values_list("pk", flat=True)
        for pk in ids.iterator(chunk_size=500):
            send_due.delay(pk, kind)
    cache.set("events:scan-ok", True, timeout=100)
