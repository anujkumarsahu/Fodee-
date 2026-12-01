from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from rest_framework.response import Response
from rest_framework.views import exception_handler


class DomainError(Exception):
    """Raised by services for business-rule violations; mapped to HTTP 400."""

    def __init__(self, message, code="domain_error"):
        super().__init__(message)
        self.message = message
        self.code = code


def api_exception_handler(exc, context):
    if isinstance(exc, DomainError):
        return Response({"error": {"code": exc.code, "message": exc.message}}, status=400)
    if isinstance(exc, DjangoValidationError):
        return Response({"error": {"code": "validation_error", "message": "; ".join(exc.messages)}}, status=400)
    if isinstance(exc, ProtectedError):  # history must never be lost: refuse, and tell the user what to do instead
        return Response({"error": {"code": "in_use", "message": "This record is used by bills, payments or other history, so it cannot be deleted. Deactivate it instead."}}, status=409)
    if isinstance(exc, IntegrityError):  # a database rule (for example a duplicate) stopped the write
        return Response({"error": {"code": "conflict", "message": "This conflicts with an existing record (it may be a duplicate). Refresh and check."}}, status=409)
    response = exception_handler(exc, context)
    if response is not None and not (isinstance(response.data, dict) and "error" in response.data):
        response.data = {"error": {"code": getattr(exc, "default_code", "error"), "message": response.data}}
    return response
