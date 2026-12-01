"""Password reset, password change and email verification.

Links are signed and expire (reset: 1 hour, verify: 3 days). Asking for a reset never reveals whether an email exists.
"""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from common.throttles import ActionScopedThrottle

from .models import AuditLog, User

VERIFY_SALT = "fodee.email-verify"
VERIFY_MAX_AGE = 3 * 24 * 3600


class _Account(APIView):
    throttle_classes = [ActionScopedThrottle]
    action_throttle_scopes = {"post": "account"}
    action = "post"


def send_verification_email(user):
    token = signing.dumps({"u": user.pk, "e": user.email}, salt=VERIFY_SALT)
    link = f"{settings.FRONTEND_URL}/verify-email?token={token}"
    send_mail("Confirm your Fodee email", f"Hi {user.full_name},\n\nConfirm your email: {link}\n\nThis link works for 3 days.", settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)


def _revoke_sessions(user):
    """Sign the user out everywhere: every refresh token they hold stops working."""
    try:
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
        for t in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=t)
    except Exception:  # blacklist app not installed: nothing to revoke
        pass


class ForgotPasswordView(_Account):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True).first() if email else None
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            link = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={default_token_generator.make_token(user)}"
            send_mail("Reset your Fodee password", f"Hi {user.full_name},\n\nChoose a new password: {link}\n\nThis link works for 1 hour. If you did not ask for it, ignore this email.", settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)
            AuditLog.record(None, "auth.password_reset_requested", user)
        return Response({"detail": "If that email has an account, a reset link is on its way."})  # same answer either way


class ResetPasswordView(_Account):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(str(request.data.get("uid", "")))), is_active=True)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            user = None
        if user is None or not default_token_generator.check_token(user, str(request.data.get("token", ""))):
            return Response({"error": {"code": "invalid_link", "message": "This reset link is invalid or has expired."}}, status=400)
        password = str(request.data.get("password", ""))
        try:
            validate_password(password, user)
        except Exception as e:
            raise serializers.ValidationError({"password": list(getattr(e, "messages", [str(e)]))}) from e
        user.set_password(password)  # also invalidates the link: the token is tied to the old password hash
        user.failed_login_count, user.locked_until = 0, None
        user.save(update_fields=["password", "failed_login_count", "locked_until"])
        _revoke_sessions(user)
        AuditLog.record(user, "auth.password_reset", user)
        return Response({"detail": "Password updated. You can log in now."})


class ChangePasswordView(_Account):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        if not user.check_password(str(request.data.get("current_password", ""))):
            raise serializers.ValidationError({"current_password": "Current password is wrong."})
        new = str(request.data.get("new_password", ""))
        if new == str(request.data.get("current_password", "")):
            raise serializers.ValidationError({"new_password": "Choose a different password."})
        try:
            validate_password(new, user)
        except Exception as e:
            raise serializers.ValidationError({"new_password": list(getattr(e, "messages", [str(e)]))}) from e
        user.set_password(new)
        user.save(update_fields=["password"])
        _revoke_sessions(user)
        AuditLog.record(user, "auth.password_changed", user)
        return Response({"detail": "Password changed. Please log in again."})


class VerifyEmailView(_Account):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            data = signing.loads(str(request.data.get("token", "")), salt=VERIFY_SALT, max_age=VERIFY_MAX_AGE)
            user = User.objects.get(pk=data["u"], email=data["e"])
        except (signing.BadSignature, User.DoesNotExist, KeyError):
            return Response({"error": {"code": "invalid_link", "message": "This confirmation link is invalid or has expired."}}, status=400)
        if not user.email_verified:
            user.email_verified = True
            user.save(update_fields=["email_verified"])
        return Response({"detail": "Email confirmed."})


class ResendVerificationView(_Account):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.email_verified:
            return Response({"detail": "Your email is already confirmed."})
        send_verification_email(request.user)
        return Response({"detail": "Confirmation email sent."}, status=status.HTTP_200_OK)
