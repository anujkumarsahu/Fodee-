from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from common.models import TimeStampedModel


class SupportTicket(TimeStampedModel):
    class Category(models.TextChoices):
        COMPLAINT = "complaint", "Complaint"
        PAYMENT_DISPUTE = "payment_dispute", "Payment dispute"
        REFUND = "refund", "Refund enquiry"
        INCORRECT_BILL = "incorrect_bill", "Incorrect bill"
        DISCOUNT = "discount_not_applied", "Discount not applied"
        PAYOUT = "payout_delay", "Payout delay"
        COMMISSION = "commission", "Commission query"
        FRAUD = "fraud", "Suspected fraud"
        PRIVACY = "privacy", "Privacy request"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        TRIAGE = "triage", "Triage"
        WAITING_CUSTOMER = "waiting_customer", "Waiting for customer"
        WAITING_VENUE = "waiting_venue", "Waiting for venue"
        ESCALATED = "escalated", "Escalated"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"
        REOPENED = "reopened", "Reopened"

    class Priority(models.TextChoices):
        CRITICAL = "critical", "Critical"
        HIGH = "high", "High"
        NORMAL = "normal", "Normal"
        LOW = "low", "Low"

    # first-response / resolution targets in hours, by priority
    SLA_HOURS = {"critical": (1, 4), "high": (4, 24), "normal": (24, 72), "low": (48, 120)}
    HIGH_PRIORITY_CATEGORIES = {"payment_dispute", "fraud", "privacy"}

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tickets")
    restaurant = models.ForeignKey("restaurants.Restaurant", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    category = models.CharField(max_length=24, choices=Category.choices, default=Category.OTHER)
    subject = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL, db_index=True)
    related_bill = models.ForeignKey("billing.Bill", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    first_response_due_at = models.DateTimeField(null=True, blank=True)
    first_response_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    resolution_code = models.CharField(max_length=40, blank=True)
    resolution_notes = models.TextField(blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    satisfaction = models.PositiveSmallIntegerField(null=True, blank=True)

    @property
    def number(self):
        return f"CS-{self.pk:06d}"

    def set_sla(self, start=None):
        from datetime import timedelta

        from django.utils import timezone
        start = start or timezone.now()
        first, resolve = self.SLA_HOURS[self.priority]
        self.first_response_due_at, self.due_at = start + timedelta(hours=first), start + timedelta(hours=resolve)

    @property
    def sla_breached(self):
        from django.utils import timezone
        now = timezone.now()
        if self.status in ("resolved", "closed"):
            return bool(self.resolved_at and self.due_at and self.resolved_at > self.due_at)
        late_first = self.first_response_due_at and not self.first_response_at and now > self.first_response_due_at
        return bool(late_first or (self.due_at and now > self.due_at))
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_tickets")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            Lower("subject"), "user", condition=~models.Q(status__in=["resolved", "closed"]), name="one_open_ticket_per_user_subject")]


class SupportMessage(TimeStampedModel):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.TextField()
    is_internal = models.BooleanField(default=False)
