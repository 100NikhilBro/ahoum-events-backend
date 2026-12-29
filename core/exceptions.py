import logging

from django.http import JsonResponse
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Unhandled API exception")
        return Response(
            {"detail": "Internal server error", "code": "internal_error"}, status=500
        )

    data = response.data
    if isinstance(data, dict) and "detail" in data and isinstance(data["detail"], str):
        detail = data["detail"]
        code = getattr(detail, "code", "error")
    elif isinstance(data, list) and data and hasattr(data[0], "code"):
        detail = data[0]
        code = detail.code
    else:
        code = "validation_error"
        detail = _first_message(data)
    response.data = {"detail": str(detail), "code": code}
    return response


def _first_message(value):
    if isinstance(value, dict) and value:
        field, nested = next(iter(value.items()))
        return f"{field}: {_first_message(nested)}"
    if isinstance(value, list) and value:
        return _first_message(value[0])
    return str(value) or "Invalid input"


def missing_route(request, exception):
    return JsonResponse({"detail": "Not found.", "code": "not_found"}, status=404)
