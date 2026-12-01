from django.conf import settings
from django.db import models
from django.utils import timezone

from common.models import TimeStampedModel


class CustomerProfile(TimeStampedModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="customer_profile")
    preferred_city = models.ForeignKey("locations.City", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    marketing_consent = models.BooleanField(default=False)
    notify_email = models.BooleanField(default=True)

    def __str__(self):
        return f"Profile<{self.user_id}>"


class StudentVerification(TimeStampedModel):
    class Method(models.TextChoices):
        UNIVERSITY_EMAIL = "university_email", "University email"
        STUDENT_ID = "student_id", "Student ID"
        PROVIDER = "provider", "Verification provider"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_verifications")
    method = models.CharField(max_length=32, choices=Method.choices)
    institution = models.CharField(max_length=150, blank=True)
    university_email = models.EmailField(blank=True)
    student_id_reference = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    expires_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint("user", condition=models.Q(status="pending"), name="one_pending_verification_per_user"),
        ]
        ordering = ["-submitted_at"]


def is_verified_student(user, at=None) -> bool:
    """Student discounts are only available to verified, unexpired students."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    at = at or timezone.now()
    return (
        StudentVerification.objects.filter(user=user, status=StudentVerification.Status.APPROVED)
        .filter(models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=at))
        .exists()
    )
