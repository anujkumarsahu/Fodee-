import secrets

from django.conf import settings
from django.db import models

from common.models import TimeStampedModel


def new_bill_number():
    return "FD-" + secrets.token_hex(4).upper()


class Bill(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PRICED = "priced", "Priced for customer"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"

    bill_number = models.CharField(max_length=20, unique=True, default=new_bill_number)
    branch = models.ForeignKey("restaurants.RestaurantBranch", on_delete=models.PROTECT, related_name="bills")
    table = models.ForeignKey("dining.RestaurantTable", null=True, blank=True, on_delete=models.SET_NULL, related_name="bills")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="bills")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN, db_index=True)
    currency = models.CharField(max_length=3)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discounted_subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_rate_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_payable = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pricing_snapshot = models.JSONField(default=dict, blank=True)
    priced_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.bill_number


class BillItem(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name="items")
    menu_item = models.ForeignKey("menus.MenuItem", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=150)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)


class BillDiscount(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name="discounts")
    rule = models.ForeignKey("discounts.DiscountRule", null=True, on_delete=models.SET_NULL, related_name="+")
    rule_name = models.CharField(max_length=150)
    kind = models.CharField(max_length=16)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    sequence = models.PositiveIntegerField()

    class Meta:
        ordering = ["sequence"]
