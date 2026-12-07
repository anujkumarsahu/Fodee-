from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils.text import slugify

from common.models import TimeStampedModel


class MediaAsset(TimeStampedModel):
    class Kind(models.TextChoices):
        PHOTO = "photo", "Photo"
        VIDEO = "video", "Video"
        FLYER = "flyer", "Flyer"

    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.CASCADE, related_name="media_assets")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    title = models.CharField(max_length=150)
    url = models.URLField(max_length=500)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")


class MarketingCampaign(TimeStampedModel):
    class Platform(models.TextChoices):
        TIKTOK = "tiktok", "TikTok"
        INSTAGRAM = "instagram", "Instagram"
        YOUTUBE = "youtube", "YouTube"
        FLYER = "flyer", "Flyer"
        EMAIL = "email", "Email"
        BLOG = "blog", "Blog"

    class Segment(models.TextChoices):
        GENERAL = "general", "General customers"
        ASU = "asu", "ASU students"
        STUDENTS = "students", "Other verified students"
        CITY = "city", "City-specific"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCHEDULED = "scheduled", "Scheduled"
        PUBLISHED = "published", "Published"
        CANCELLED = "cancelled", "Cancelled"

    restaurant = models.ForeignKey("restaurants.Restaurant", null=True, blank=True, on_delete=models.CASCADE, related_name="campaigns")
    title = models.CharField(max_length=200)
    platform = models.CharField(max_length=12, choices=Platform.choices)
    segment = models.CharField(max_length=12, choices=Segment.choices, default=Segment.GENERAL)
    asset = models.ForeignKey(MediaAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="campaigns")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    scheduled_for = models.DateTimeField(null=True, blank=True)
    published_url = models.URLField(max_length=500, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    metrics = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(Lower("title"), "restaurant", name="uniq_campaign_title_per_restaurant", condition=models.Q(restaurant__isnull=False)),
            models.UniqueConstraint(Lower("title"), name="uniq_platform_campaign_title", condition=models.Q(restaurant__isnull=True)),
        ]


class BlogPost(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, max_length=220, blank=True)
    content = models.TextField()
    featured_image_url = models.URLField(max_length=500, blank=True)
    restaurant = models.ForeignKey("restaurants.Restaurant", null=True, blank=True, on_delete=models.SET_NULL, related_name="blog_posts")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    seo_title = models.CharField(max_length=70, blank=True)
    seo_description = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-published_at", "-created_at"]
        constraints = [models.UniqueConstraint(Lower("title"), name="uniq_blog_title_ci")]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title) or "post"
            slug, n = base, 2
            while BlogPost.objects.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)


class MarketingRequest(TimeStampedModel):
    """A restaurant's request for one of the free marketing services, tracked from request to evidence (SRS section 12)."""

    class Service(models.TextChoices):
        LISTING = "listing", "App and website listing"
        PHOTOGRAPHY = "photography", "Photography"
        VIDEO = "video", "Short-form video"
        SOCIAL = "social", "Social posting"
        FLYER = "flyer", "Flyer circulation"
        BLOG = "blog", "Food blogging / editorial"
        OTHER = "other", "Other promotion"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        ELIGIBILITY_REVIEW = "eligibility_review", "Eligibility review"
        ACCEPTED = "accepted", "Accepted"
        WAITLISTED = "waitlisted", "Waitlisted"
        DECLINED = "declined", "Declined"
        BRIEF_CONFIRMED = "brief_confirmed", "Brief confirmed"
        SCHEDULED = "scheduled", "Scheduled"
        IN_PRODUCTION = "in_production", "In production"
        VENUE_REVIEW = "venue_review", "Venue review"
        APPROVED = "approved", "Approved by venue"
        PUBLISHED = "published", "Published / delivered"
        EVIDENCE_ATTACHED = "evidence_attached", "Evidence attached"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    # allowed forward moves
    FLOW = {
        "requested": {"eligibility_review", "cancelled"},
        "eligibility_review": {"accepted", "waitlisted", "declined"},
        "waitlisted": {"accepted", "declined", "cancelled"},
        "accepted": {"brief_confirmed", "cancelled"},
        "brief_confirmed": {"scheduled", "cancelled"},
        "scheduled": {"in_production", "cancelled"},
        "in_production": {"venue_review"},
        "venue_review": {"approved", "in_production"},
        "approved": {"published"},
        "published": {"evidence_attached"},
        "evidence_attached": {"completed"},
        "declined": set(), "completed": set(), "cancelled": set(),
    }

    restaurant = models.ForeignKey("restaurants.Restaurant", on_delete=models.CASCADE, related_name="marketing_requests")
    service = models.CharField(max_length=14, choices=Service.choices)
    objective = models.CharField(max_length=500)
    target_audience = models.CharField(max_length=200, blank=True)
    preferred_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    status_reason = models.CharField(max_length=255, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    consent_release_at = models.DateTimeField(null=True, blank=True)  # photo/video release for people, venue access, music
    venue_approved_at = models.DateTimeField(null=True, blank=True)
    scheduled_for = models.DateTimeField(null=True, blank=True)
    publication_url = models.URLField(max_length=500, blank=True)
    evidence_url = models.URLField(max_length=500, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            "restaurant", "service", Lower("objective"), name="one_active_request_per_objective",
            condition=~models.Q(status__in=["completed", "cancelled", "declined"]))]


class MarketingRequestEvent(models.Model):
    request = models.ForeignKey(MarketingRequest, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20)
    to_status = models.CharField(max_length=20)
    note = models.CharField(max_length=255, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
