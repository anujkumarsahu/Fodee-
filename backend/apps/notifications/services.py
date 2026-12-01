"""One place to tell users things: an in-app notification plus an email (sent after the DB transaction commits).

Notifying must never break a business action (a payment must succeed even if the mail server is down),
so email errors are logged and swallowed.
"""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction

from .models import Notification

log = logging.getLogger(__name__)


def _send_email(to: str, subject: str, body: str) -> None:
    try:
        send_mail(f"[Fodee] {subject}", f"{body}\n\n-- Fodee", settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)
    except Exception:  # noqa: BLE001
        log.exception("Could not send notification email to %s", to)


def notify(user, title: str, body: str = "", *, email: bool = True):
    """Create an in-app notification for ``user`` and (optionally) email them after commit."""
    if user is None or not getattr(user, "is_active", True):
        return None
    note = Notification.objects.create(user=user, title=title[:150], body=body)
    if email and user.email:
        transaction.on_commit(lambda: _send_email(user.email, title, body))
    return note


def money(amount, currency) -> str:
    return f"{currency} {amount}"
