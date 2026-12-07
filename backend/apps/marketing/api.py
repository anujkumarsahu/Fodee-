from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.permissions import SAFE_METHODS, AllowAny

from common.permissions import IsMarketingOrAdmin, is_platform_admin
from common.validation import UniqueNameMixin

from .models import BlogPost, MarketingCampaign, MediaAsset


class MediaAssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = MediaAsset
        fields = ["id", "restaurant", "kind", "title", "url", "created_at"]


class CampaignSerializer(UniqueNameMixin, serializers.ModelSerializer):
    unique_name_scope = ("restaurant",)
    unique_name_field = "title"
    unique_name_label = "campaign"

    class Meta:
        model = MarketingCampaign
        fields = [
            "id", "restaurant", "title", "platform", "segment", "asset", "status", "scheduled_for",
            "published_url", "published_at", "metrics",
        ]

    def validate(self, attrs):
        attrs = super().validate(attrs)  # keeps the duplicate-title check
        if attrs.get("status") == "published" and not (attrs.get("published_url") or getattr(self.instance, "published_url", "")):
            raise serializers.ValidationError({"published_url": "A published campaign needs its URL."})
        return attrs


class BlogSerializer(UniqueNameMixin, serializers.ModelSerializer):
    unique_name_scope = ()
    unique_name_field = "title"
    unique_name_label = "blog post"
    restaurant_name = serializers.CharField(source="restaurant.name", read_only=True, default=None)

    class Meta:
        model = BlogPost
        fields = [
            "id", "title", "slug", "content", "featured_image_url", "restaurant", "restaurant_name",
            "seo_title", "seo_description", "status", "published_at",
        ]
        read_only_fields = ["slug"]


class MediaAssetViewSet(viewsets.ModelViewSet):
    serializer_class = MediaAssetSerializer
    permission_classes = [IsMarketingOrAdmin]
    queryset = MediaAsset.objects.select_related("restaurant")
    filterset_fields = ["restaurant", "kind"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class CampaignViewSet(viewsets.ModelViewSet):
    serializer_class = CampaignSerializer
    permission_classes = [IsMarketingOrAdmin]
    queryset = MarketingCampaign.objects.select_related("restaurant")
    filterset_fields = ["restaurant", "platform", "segment", "status"]

    def perform_update(self, serializer):
        c = serializer.save()
        if c.status == "published" and not c.published_at:
            c.published_at = timezone.now()
            c.save(update_fields=["published_at"])


class BlogViewSet(viewsets.ModelViewSet):
    """Public: published posts only. Marketing/admin: everything."""

    serializer_class = BlogSerializer
    queryset = BlogPost.objects.select_related("restaurant")
    lookup_field = "slug"
    filterset_fields = ["restaurant", "status"]
    search_fields = ["title", "content"]

    def get_permissions(self):
        return [AllowAny()] if self.request.method in SAFE_METHODS else [IsMarketingOrAdmin()]

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if user.is_authenticated and (is_platform_admin(user) or user.role == "marketing_manager"):
            return qs
        return qs.filter(status="published")

    def perform_create(self, serializer):
        post = serializer.save(author=self.request.user)
        if post.status == "published" and not post.published_at:
            post.published_at = timezone.now()
            post.save(update_fields=["published_at"])

    def perform_update(self, serializer):
        post = serializer.save()
        if post.status == "published" and not post.published_at:
            post.published_at = timezone.now()
            post.save(update_fields=["published_at"])


# ---------------- free marketing service requests (SRS section 12) ----------------
from datetime import timedelta  # noqa: E402

from django.conf import settings  # noqa: E402
from rest_framework.decorators import action  # noqa: E402
from rest_framework.permissions import IsAuthenticated  # noqa: E402
from rest_framework.response import Response  # noqa: E402

from apps.notifications.services import notify  # noqa: E402
from apps.system.models import AuditLog  # noqa: E402
from common.exceptions import DomainError  # noqa: E402
from common.permissions import manageable_restaurant_ids  # noqa: E402
from common.scoping import is_restaurant_side  # noqa: E402

from .models import MarketingRequest, MarketingRequestEvent  # noqa: E402

MEDIA_SERVICES = {"photography", "video"}


class MarketingRequestSerializer(serializers.ModelSerializer):
    restaurant_name = serializers.CharField(source="restaurant.name", read_only=True)
    events = serializers.SerializerMethodField()

    class Meta:
        model = MarketingRequest
        fields = [
            "id", "restaurant", "restaurant_name", "service", "objective", "target_audience", "preferred_date", "status",
            "status_reason", "assigned_to", "consent_release_at", "venue_approved_at", "scheduled_for", "publication_url",
            "evidence_url", "completed_at", "events", "created_at",
        ]
        read_only_fields = [
            "status", "status_reason", "assigned_to", "consent_release_at", "venue_approved_at", "scheduled_for",
            "publication_url", "evidence_url", "completed_at", "created_at",
        ]

    def get_events(self, obj):
        return [{"from": e.from_status, "to": e.to_status, "note": e.note, "at": e.created_at, "by": getattr(e.actor, "email", None)} for e in obj.events.all()]

    def validate_restaurant(self, restaurant):
        ids = manageable_restaurant_ids(self.context["request"].user)
        if ids is not None and restaurant.id not in ids:
            raise serializers.ValidationError("You can only request services for your own restaurant.")
        if restaurant.status != "approved":
            raise serializers.ValidationError("Free marketing is available once your restaurant is approved.")
        return restaurant

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None and MarketingRequest.objects.filter(
            restaurant=attrs["restaurant"], service=attrs["service"], objective__iexact=attrs["objective"].strip()
        ).exclude(status__in=["completed", "cancelled", "declined"]).exists():
            raise serializers.ValidationError("You already have an active request for this. Check its progress under My requests.")
        return attrs


class MarketingRequestViewSet(viewsets.ModelViewSet):
    """Restaurants request and approve; marketing staff review, schedule and attach evidence."""

    serializer_class = MarketingRequestSerializer
    permission_classes = [IsAuthenticated]
    queryset = MarketingRequest.objects.select_related("restaurant").prefetch_related("events__actor")
    http_method_names = ["get", "post", "head", "options"]
    filterset_fields = ["status", "service", "restaurant"]

    def _staff(self):
        u = self.request.user
        return is_platform_admin(u) or u.role == "marketing_manager"

    def get_queryset(self):
        qs = super().get_queryset()
        if self._staff():
            return qs
        if is_restaurant_side(self.request.user):
            return qs.filter(restaurant_id__in=manageable_restaurant_ids(self.request.user))
        return qs.none()

    def perform_create(self, serializer):
        if not is_restaurant_side(self.request.user) and not self._staff():
            raise DomainError("Only restaurants can request marketing services.", "forbidden")
        r = serializer.validated_data["restaurant"]
        start = timezone.now() - timedelta(days=30)
        used = MarketingRequest.objects.filter(restaurant=r, created_at__gte=start).exclude(status__in=["declined", "cancelled"]).count()
        if used >= settings.FODEE_MARKETING_MONTHLY_LIMIT:
            raise DomainError(f"Free marketing is limited to {settings.FODEE_MARKETING_MONTHLY_LIMIT} requests every 30 days.", "limit_reached")
        if MarketingRequest.objects.filter(restaurant=r, service=serializer.validated_data["service"]).exclude(status__in=["declined", "completed", "cancelled"]).exists():
            raise DomainError("You already have an open request for this service.", "duplicate_request")
        req = serializer.save(requested_by=self.request.user)
        MarketingRequestEvent.objects.create(request=req, from_status="", to_status=req.status, actor=self.request.user)

    def _move(self, req, to, note="", **fields):
        if to not in MarketingRequest.FLOW.get(req.status, set()):
            raise DomainError(f"Cannot move a {req.status.replace('_', ' ')} request to {to.replace('_', ' ')}.", "bad_transition")
        old, req.status, req.status_reason = req.status, to, note[:255]
        for k, v in fields.items():
            setattr(req, k, v)
        req.save()
        MarketingRequestEvent.objects.create(request=req, from_status=old, to_status=to, note=note[:255], actor=self.request.user)
        AuditLog.record(self.request.user, f"marketing.{to}", req, {"from": old})
        notify(req.restaurant.owner, f"Marketing request: {to.replace('_', ' ')}", f"{req.get_service_display()} is now {to.replace('_', ' ')}." + (f" {note}" if note else ""))
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        """Staff moves the request along. Rules: decline/waitlist need a reason; media work needs a signed release; completion needs evidence."""
        if not self._staff():
            raise DomainError("Only marketing staff can do this.", "forbidden")
        req, to, note = self.get_object(), request.data.get("to"), str(request.data.get("note", "")).strip()
        extra = {}
        if to in ("declined", "waitlisted") and not note:
            raise DomainError("A reason is required.", "reason_required")
        if to == "in_production" and req.service in MEDIA_SERVICES and not req.consent_release_at:
            raise DomainError("The venue's written release (consent) is required before production.", "release_required")
        if to == "scheduled":
            when = request.data.get("scheduled_for")
            if not when:
                raise DomainError("Choose a date and time.", "date_required")
            extra["scheduled_for"] = when
        if to == "accepted":
            extra["assigned_to"] = request.user
        if to == "published":
            url = str(request.data.get("publication_url", "")).strip()
            if not url:
                raise DomainError("Add the publication or delivery link.", "url_required")
            extra["publication_url"] = url
        if to == "evidence_attached":
            url = str(request.data.get("evidence_url", "")).strip()
            if not url:
                raise DomainError("Add a link to the evidence (screenshot, post or delivery proof).", "url_required")
            extra["evidence_url"] = url
        if to == "completed":
            extra["completed_at"] = timezone.now()
        return self._move(req, to, note, **extra)

    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        """The restaurant confirms the written release for people, venue access and music."""
        req = self.get_object()
        if not is_restaurant_side(request.user):
            raise DomainError("Only the restaurant can give the release.", "forbidden")
        req.consent_release_at = timezone.now()
        req.save(update_fields=["consent_release_at", "updated_at"])
        AuditLog.record(request.user, "marketing.release_given", req)
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """The restaurant approves the finished work before it is published."""
        req = self.get_object()
        if not is_restaurant_side(request.user):
            raise DomainError("Only the restaurant can approve the work.", "forbidden")
        return self._move(req, "approved", str(request.data.get("note", "")), venue_approved_at=timezone.now())

    @action(detail=True, methods=["post"])
    def request_changes(self, request, pk=None):
        req = self.get_object()
        if not is_restaurant_side(request.user):
            raise DomainError("Only the restaurant can ask for changes.", "forbidden")
        note = str(request.data.get("note", "")).strip()
        if not note:
            raise DomainError("Say what should change.", "reason_required")
        return self._move(req, "in_production", note)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        req = self.get_object()
        if not (is_restaurant_side(request.user) or self._staff()):
            raise DomainError("Not allowed.", "forbidden")
        return self._move(req, "cancelled", str(request.data.get("note", "")))
