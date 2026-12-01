"""Cookie-based refresh-token handling (SRS 15.2).

Web clients never see the refresh token: it lives in an HttpOnly, SameSite cookie scoped to /api/v1/auth/.
Native/API clients can send ``X-Fodee-Client: native`` to receive the refresh token in the JSON body instead.
Cookie-authenticated requests must also carry ``X-Fodee-Client: web`` (custom header = CSRF defence on top of SameSite).
"""
from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView, TokenRefreshView

COOKIE = "fodee_refresh"
COOKIE_PATH = "/api/v1/auth/"
HEADER = "HTTP_X_FODEE_CLIENT"


def _client(request):
    return request.META.get(HEADER, "").lower()


def _set_cookie(response, refresh):
    response.set_cookie(
        COOKIE, refresh, max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        httponly=True, secure=not settings.DEBUG and settings.SESSION_COOKIE_SECURE, samesite="Lax", path=COOKIE_PATH,
    )


def _clear_cookie(response):
    response.delete_cookie(COOKIE, path=COOKIE_PATH, samesite="Lax")


def _finish(request, response):
    """Move the refresh token from the body into the cookie for web clients."""
    refresh = response.data.get("refresh") if isinstance(response.data, dict) else None
    if refresh and _client(request) != "native":
        _set_cookie(response, refresh)
        del response.data["refresh"]
    return response


MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15


class LoginView(TokenObtainPairView):
    """Login with a lock-out: 5 wrong passwords lock the account for 15 minutes (slows password guessing)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request, *args, **kwargs):
        from datetime import timedelta

        from django.utils import timezone

        from apps.system.models import AuditLog, User

        email = str(request.data.get("email", "")).strip().lower()
        user = User.objects.filter(email__iexact=email).first() if email else None
        if user and user.locked_until and user.locked_until > timezone.now():
            return Response({"error": {"code": "locked", "message": f"Too many failed attempts. Try again in {LOCK_MINUTES} minutes or contact support."}}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        failed = False
        try:
            response = super().post(request, *args, **kwargs)
        except (AuthenticationFailed, InvalidToken, TokenError):
            if not user:
                raise
            failed, response = True, None
        if user:
            if not failed:
                if user.failed_login_count or user.locked_until:
                    User.objects.filter(pk=user.pk).update(failed_login_count=0, locked_until=None)
            elif user.is_active:
                count = user.failed_login_count + 1
                lock = count >= MAX_FAILED_LOGINS
                User.objects.filter(pk=user.pk).update(failed_login_count=0 if lock else count, locked_until=timezone.now() + timedelta(minutes=LOCK_MINUTES) if lock else None)
                if lock:
                    AuditLog.record(None, "auth.account_locked", user, {"minutes": LOCK_MINUTES})
        if failed:
            return Response({"error": {"code": "invalid_credentials", "message": "Incorrect email or password."}}, status=status.HTTP_401_UNAUTHORIZED)
        return _finish(request, response)


class _CookieMixin:
    def _with_cookie(self, request):
        """Return a mutable data dict that carries the refresh token from the cookie when the body has none."""
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        if not data.get("refresh") and request.COOKIES.get(COOKIE):
            if _client(request) != "web":
                return None
            data["refresh"] = request.COOKIES[COOKIE]
        return data


class RefreshView(_CookieMixin, TokenRefreshView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
    serializer_class = TokenRefreshSerializer

    def post(self, request, *args, **kwargs):
        data = self._with_cookie(request)
        if data is None or not data.get("refresh"):
            return Response({"error": {"code": "no_session", "message": "Not signed in."}}, status=status.HTTP_401_UNAUTHORIZED)
        serializer = self.get_serializer(data=data)
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            resp = Response({"error": {"code": "session_expired", "message": "Please sign in again."}}, status=status.HTTP_401_UNAUTHORIZED)
            _clear_cookie(resp)
            return resp
        return _finish(request, Response(serializer.validated_data, status=status.HTTP_200_OK))


class LogoutView(_CookieMixin, TokenBlacklistView):
    def post(self, request, *args, **kwargs):
        data = self._with_cookie(request) or {}
        if data.get("refresh"):
            serializer = self.get_serializer(data=data)
            if serializer.is_valid():
                pass  # blacklisted by the serializer
        resp = Response({}, status=status.HTTP_200_OK)
        _clear_cookie(resp)
        return resp
