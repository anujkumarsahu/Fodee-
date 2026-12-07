from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils.text import slugify

from common.append_only import ImmutableMixin, forbid_delete
from common.models import SoftDeleteModel, TimeStampedModel


class Restaurant(TimeStampedModel, SoftDeleteModel):
    class Category(models.TextChoices):
        RESTAURANT = "restaurant", "Restaurant"
        CAFE = "cafe", "Cafe"
        BAR = "bar", "Bar"
        FAST_FOOD = "fast_food", "Fast Food"
        OTHER = "other", "Other food business"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUSPENDED = "suspended", "Suspended"
        UNDER_REVIEW = "under_review", "Under review"
        NEEDS_INFORMATION = "needs_information", "Needs information"
        AGREEMENT_PENDING = "agreement_pending", "Agreement pending"
        READY_FOR_TEST = "ready_for_test", "Ready for test"
        CLOSED = "closed", "Closed / offboarded"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_restaurants")
    name = models.CharField(max_length=150)
    legal_name = models.CharField(max_length=200, blank=True)
    slug = models.SlugField(unique=True, max_length=170)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.RESTAURANT, db_index=True)
    cuisine = models.CharField(max_length=100, blank=True)
    contact_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    rejection_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("name"), condition=models.Q(is_deleted=False), name="uniq_restaurant_name_ci"),
        ]
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or "restaurant"
            slug, n = base, 2
            while Restaurant.objects.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class RestaurantBranch(TimeStampedModel, SoftDeleteModel):
    """Each branch has its own location, hours, menu, offers and settlement mapping."""

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="branches")
    city = models.ForeignKey("locations.City", on_delete=models.PROTECT, related_name="branches")
    name = models.CharField(max_length=150, default="Main")
    address = models.CharField(max_length=255)
    phone = models.CharField(max_length=32, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    operating_hours = models.JSONField(default=dict, blank=True, help_text='{"mon": ["11:00","22:00"], ...}')
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint("restaurant", Lower("name"), condition=models.Q(is_deleted=False), name="uniq_branch_name_ci"),
        ]
        ordering = ["restaurant__name", "name"]

    def __str__(self):
        return f"{self.restaurant.name} - {self.name}"

    @property
    def is_public(self):
        return self.is_active and not self.is_deleted and self.restaurant.status == Restaurant.Status.APPROVED


class RestaurantStaff(TimeStampedModel):
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="staff")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="staff_memberships")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["restaurant", "user"], name="uniq_restaurant_staff")]


class RestaurantStatusEvent(ImmutableMixin, models.Model):
    """Who moved a restaurant between onboarding states, when and why (SRS section 11)."""

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="status_events")
    from_status = models.CharField(max_length=20)
    to_status = models.CharField(max_length=20)
    reason = models.CharField(max_length=255, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class RestaurantAgreement(ImmutableMixin, models.Model):
    """The commercial agreement a restaurant accepted: version, who, when and the fee in force at that time."""

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="agreements")
    version = models.CharField(max_length=40)
    accepted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    accepted_at = models.DateTimeField(auto_now_add=True)
    terms_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["restaurant", "version"], name="uniq_agreement_version")]


forbid_delete(RestaurantStatusEvent, RestaurantAgreement)
