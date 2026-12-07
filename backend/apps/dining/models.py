import secrets

from django.conf import settings
from django.db import models

from common.models import TimeStampedModel


class RestaurantTable(TimeStampedModel):
    branch = models.ForeignKey("restaurants.RestaurantBranch", on_delete=models.CASCADE, related_name="tables")
    label = models.CharField(max_length=32)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "label"], name="uniq_table_label_per_branch")]
        ordering = ["branch_id", "label"]

    def __str__(self):
        return f"{self.branch} / {self.label}"


def _token():
    return secrets.token_urlsafe(24)


class QRCode(TimeStampedModel):
    """Identifies a branch (and optionally a table). It is NOT proof of payment or authorisation."""

    branch = models.ForeignKey("restaurants.RestaurantBranch", on_delete=models.CASCADE, related_name="qr_codes")
    table = models.ForeignKey(RestaurantTable, null=True, blank=True, on_delete=models.CASCADE, related_name="qr_codes")
    token = models.CharField(max_length=64, unique=True, default=_token)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["branch", "table"], condition=models.Q(is_active=True, table__isnull=False), name="one_active_qr_per_table"),
            models.UniqueConstraint(fields=["branch"], condition=models.Q(is_active=True, table__isnull=True), name="one_active_branch_qr"),
        ]


class DiningSession(TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    qr_code = models.ForeignKey(QRCode, on_delete=models.PROTECT, related_name="sessions")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dining_sessions")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["qr_code", "customer"], condition=models.Q(status="active"), name="one_active_session_per_qr_customer")]
