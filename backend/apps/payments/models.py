from django.conf import settings
from django.db import models

from common.append_only import forbid_delete
from common.models import TimeStampedModel


class PaymentTransaction(TimeStampedModel):
    class Status(models.TextChoices):
        INITIATED = "initiated", "Initiated"
        PENDING = "pending", "Pending"
        SUCCESSFUL = "successful", "Successful"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        PARTIALLY_REFUNDED = "partially_refunded", "Partially refunded"
        REFUNDED = "refunded", "Refunded"
        DISPUTED = "disputed", "Disputed"

    bill = models.ForeignKey("billing.Bill", on_delete=models.PROTECT, related_name="payments")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payments")
    provider = models.CharField(max_length=32)
    provider_reference = models.CharField(max_length=128, unique=True)
    provider_payment_id = models.CharField(max_length=128, blank=True, db_index=True)  # the provider's own payment id, set by the signed webhook
    checkout_url = models.TextField(blank=True)  # hosted page (Stripe); empty for widget-based providers
    checkout_data = models.JSONField(default=dict, blank=True)  # PUBLIC widget data only (Razorpay key id, order id); never secrets
    idempotency_key = models.CharField(max_length=128, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    refunded_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    failure_reason = models.CharField(max_length=255, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint("bill", condition=models.Q(status__in=["initiated", "pending", "successful", "partially_refunded", "refunded", "disputed"]), name="one_live_payment_per_bill"),
        ]
        ordering = ["-created_at"]


class PaymentRefund(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending provider confirmation"
        AWAITING_APPROVAL = "awaiting_approval", "Awaiting second approval"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        REJECTED = "rejected", "Rejected"

    payment = models.ForeignKey(PaymentTransaction, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    reason = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    provider_reference = models.CharField(max_length=128, blank=True)
    idempotency_key = models.CharField(max_length=128, unique=True, null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True)


class Dispute(TimeStampedModel):
    """A customer/bank dispute (chargeback) against a captured payment. Never deleted; the outcome adjusts the ledger."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        EVIDENCE_SUBMITTED = "evidence_submitted", "Evidence submitted"
        WON = "won", "Won"
        LOST = "lost", "Lost"

    payment = models.ForeignKey(PaymentTransaction, on_delete=models.PROTECT, related_name="disputes")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    reason = models.CharField(max_length=255)
    provider_reference = models.CharField(max_length=128, blank=True)
    evidence_due_at = models.DateTimeField(null=True, blank=True)
    evidence_notes = models.TextField(blank=True)
    previous_payment_status = models.CharField(max_length=20, blank=True)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["payment"], condition=models.Q(status__in=["open", "evidence_submitted"]), name="one_open_dispute_per_payment")]


class PaymentWebhookEvent(models.Model):
    provider = models.CharField(max_length=32)
    event_id = models.CharField(max_length=128)
    event_type = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    outcome = models.CharField(max_length=255, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider", "event_id"], name="uniq_webhook_event")]


forbid_delete(PaymentWebhookEvent, PaymentRefund, Dispute)
