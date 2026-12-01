from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.permissions import SAFE_METHODS, AllowAny

from common.permissions import IsMarketingOrAdmin, is_platform_admin

from .models import BlogPost, MarketingCampaign, MediaAsset


class MediaAssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = MediaAsset
        fields = ["id", "restaurant", "kind", "title", "url", "created_at"]


class CampaignSerializer(serializers.ModelSerializer):
    class Meta:
        model = MarketingCampaign
        fields = [
            "id", "restaurant", "title", "platform", "segment", "asset", "status", "scheduled_for",
            "published_url", "published_at", "metrics",
        ]

    def validate(self, attrs):
        if attrs.get("status") == "published" and not (attrs.get("published_url") or getattr(self.instance, "published_url", "")):
            raise serializers.ValidationError({"published_url": "A published campaign needs its URL."})
        return attrs


class BlogSerializer(serializers.ModelSerializer):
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
