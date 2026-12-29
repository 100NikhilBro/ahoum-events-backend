from django.conf import settings
from django.db import DatabaseError, connection
from drf_spectacular.utils import extend_schema, inline_serializer
from redis import Redis, RedisError
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

broker = (
    Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1)
    if settings.REDIS_URL
    else None
)


class HealthView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []
    http_method_names = ["get", "head"]

    @extend_schema(
        responses={
            200: inline_serializer(
                "Health", fields={"status": serializers.CharField()}
            ),
            503: inline_serializer(
                "Unavailable",
                fields={
                    "detail": serializers.CharField(),
                    "code": serializers.CharField(),
                },
            ),
        }
    )
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            if broker is not None:
                broker.ping()
        except (DatabaseError, RedisError):
            return Response(
                {"detail": "Service unavailable", "code": "unavailable"}, status=503
            )
        return Response({"status": "ok"})
