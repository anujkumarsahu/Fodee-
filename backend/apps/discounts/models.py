from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from common.models import TimeStampedModel


class DiscountRule(TimeStampedModel):
    class Kind(models.TextChoices):
        WEEKDAY = "weekday", "Weekday discount"
        HAPPY_HOUR = "happy_hour", "Happy hour"
        STUDENT = "student", "Student discount"
        WEEKEND = "weekend", "Weekend discount"
        CAMPAIGN = "campaign", "Special campaign"

    class ValueType(models.TextChoices):
        PERCENT = "percent", "Percentage"
        FIXED = "fixed", "Fixed amount"

    branch = models.ForeignKey("restaurants.RestaurantBranch", on_delete=models.CASCADE, related_name="discount_rules")
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.WEEKDAY, db_index=True)
    value_type = models.CharField(max_length=8, choices=ValueType.choices, default=ValueType.PERCENT)
    value = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    days_of_week = models.JSONField(default=list, blank=True, help_text="0=Monday .. 6=Sunday; empty = every day")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    min_bill_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    max_discount_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    student_only = models.BooleanField(default=False)
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_customer_limit = models.PositiveIntegerField(null=True, blank=True)
    stackable = models.BooleanField(default=True)
    priority = models.PositiveIntegerField(default=100, help_text="Lower numbers are applied first")
    is_active = models.BooleanField(default=True)
    is_suspended = models.BooleanField(default=False, help_text="Suspended by Fodee admin")
    terms = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint("branch", Lower("name"), name="uniq_discount_name_per_branch_ci"),
        ]
        ordering = ["priority", "id"]

    def clean(self):
        if self.value_type == self.ValueType.PERCENT and self.value is not None and self.value > Decimal("100"):
            raise ValidationError("A percentage discount cannot exceed 100.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError("End date cannot be before start date.")
        if bool(self.start_time) != bool(self.end_time):
            raise ValidationError("Provide both start time and end time, or neither.")
        for d in self.days_of_week or []:
            if not isinstance(d, int) or not 0 <= d <= 6:
                raise ValidationError("days_of_week must contain integers 0-6.")

    def __str__(self):
        return self.name


class DiscountUsage(models.Model):
    rule = models.ForeignKey(DiscountRule, on_delete=models.PROTECT, related_name="usages")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    bill = models.ForeignKey("billing.Bill", on_delete=models.CASCADE, related_name="discount_usages")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    used_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["rule", "bill"], name="uniq_usage_per_bill_rule")]
