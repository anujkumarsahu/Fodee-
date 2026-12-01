from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from common.append_only import forbid_delete
from common.models import TimeStampedModel


class ServiceChargeRule(TimeStampedModel):
    """Fodee's commission. Changes are audited; completed transactions keep their original fee."""

    class Basis(models.TextChoices):
        ORIGINAL_SUBTOTAL = "original_subtotal", "Original food subtotal"
        DISCOUNTED_SUBTOTAL = "discounted_subtotal", "Discounted subtotal"
        TOTAL_PAYABLE = "total_payable", "Total paid by customer"

    restaurant = models.ForeignKey(
        "restaurants.Restaurant", null=True, blank=True, on_delete=models.CASCADE, related_name="service_charge_rules",
        help_text="Blank = global default rule",
    )
    percentage = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(0)])
    fixed_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(0)])
    basis = models.CharField(max_length=24, choices=Basis.choices, default=Basis.DISCOUNTED_SUBTOTAL)
    currency = models.CharField(max_length=3, blank=True, help_text="Blank = any currency")
    effective_from = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint("restaurant", "currency", condition=models.Q(is_active=True, restaurant__isnull=False), name="one_active_fee_rule_per_restaurant"),
            models.UniqueConstraint("currency", condition=models.Q(is_active=True, restaurant__isnull=True), name="one_active_global_fee_rule"),
        ]
        ordering = ["-effective_from", "-id"]


class SettlementBatch(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        ON_HOLD = "on_hold", "On hold"
        RECONCILED = "reconciled", "Reconciled"

    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.PROTECT, related_name="settlement_batches")
    currency = models.CharField(max_length=3)
    total_payable = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    payout_reference = models.CharField(max_length=128, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SettlementDetail(TimeStampedModel):
    """Immutable ledger line. Refunds add a signed adjustment line; completed rows are never edited."""

    class EntryType(models.TextChoices):
        PAYMENT = "payment", "Payment"
        REFUND_ADJUSTMENT = "refund_adjustment", "Refund adjustment"

    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.PROTECT, related_name="settlement_details")
    branch = models.ForeignKey("restaurants.RestaurantBranch", on_delete=models.PROTECT, related_name="+")
    payment = models.ForeignKey("payments.PaymentTransaction", on_delete=models.PROTECT, related_name="settlement_details")
    refund = models.OneToOneField("payments.PaymentRefund", null=True, blank=True, on_delete=models.PROTECT, related_name="settlement_detail")
    batch = models.ForeignKey(SettlementBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="details")
    entry_type = models.CharField(max_length=24, choices=EntryType.choices, default=EntryType.PAYMENT)
    currency = models.CharField(max_length=3)
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2)
    fodee_fee = models.DecimalField(max_digits=12, decimal_places=2)
    restaurant_payable = models.DecimalField(max_digits=12, decimal_places=2)
    fee_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["payment"], condition=models.Q(entry_type="payment"), name="one_payment_entry_per_payment")
        ]


forbid_delete(SettlementDetail, SettlementBatch)
