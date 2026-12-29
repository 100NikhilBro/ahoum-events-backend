from secrets import compare_digest

from django.conf import settings
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Delivery
from .services import deliver, due


@extend_schema(exclude=True)
class DispatchNotifications(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []
    http_method_names = ["post"]

    def post(self, request):
        key = getattr(settings, "CRON_SECRET", "")
        header = request.headers.get("Authorization", "")
        if not key or not compare_digest(header.encode(), f"Bearer {key}".encode()):
            raise PermissionDenied()
        if request.headers.get("X-Dispatch-Check") == "1":
            return Response({"ready": True})
        counts = {}
        for kind in (Delivery.Kind.REMINDER, Delivery.Kind.FOLLOW_UP):
            ids = list(
                due(kind, timezone.now())
                .order_by("pk")
                .values_list("pk", flat=True)[:2]
            )
            for pk in ids:
                deliver(pk, kind)
            counts[kind] = len(ids)
        return Response({"processed": counts})
