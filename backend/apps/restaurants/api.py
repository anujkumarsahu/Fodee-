from django.conf import settings
from django.db.models import Q
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.notifications.services import notify
from apps.system.models import AuditLog, Role, User
from common.exceptions import DomainError
from common.permissions import IsPlatformAdmin, is_platform_admin
from common.scoping import RestaurantScopedViewSet, assert_can_manage_restaurant, is_restaurant_side
from common.validation import UniqueNameMixin

from .models import Restaurant, RestaurantBranch, RestaurantStaff


class BranchSerializer(UniqueNameMixin, serializers.ModelSerializer):
    unique_name_scope = ('restaurant',)
    unique_name_label = "branch"

    city_slug = serializers.SlugField(source="city.slug", read_only=True)
    currency = serializers.CharField(source="city.currency_code", read_only=True)

    class Meta:
        model = RestaurantBranch
        fields = [
            "id", "restaurant", "city", "city_slug", "currency", "name", "address", "phone",
            "latitude", "longitude", "operating_hours", "is_active",
        ]

    def validate_city(self, city):
        if not city.is_active:
            raise serializers.ValidationError("This city is not open yet.")
        return city

    def validate_restaurant(self, restaurant):
        assert_can_manage_restaurant(self.context["request"].user, restaurant)
        return restaurant


class RestaurantSerializer(UniqueNameMixin, serializers.ModelSerializer):
    unique_name_scope = ()
    unique_name_label = "food joint"

    branches = serializers.SerializerMethodField()
    owner_email = serializers.EmailField(write_only=True, required=False)

    class Meta:
        model = Restaurant
        fields = [
            "id", "name", "legal_name", "slug", "description", "category", "cuisine", "contact_email",
            "phone", "status", "rejection_reason", "owner", "owner_email", "branches",
        ]
        read_only_fields = ["slug", "status", "rejection_reason", "owner"]

    def get_branches(self, obj):
        qs = obj.branches.filter(is_deleted=False)
        user = self.context["request"].user
        if not is_restaurant_side(user):
            qs = qs.filter(is_active=True)
        return BranchSerializer(qs, many=True, context=self.context).data

    def create(self, data):
        request = self.context["request"]
        owner_email = data.pop("owner_email", None)
        if is_platform_admin(request.user):
            if not owner_email:
                raise serializers.ValidationError({"owner_email": "Admins must supply the owner's email."})
            owner = User.objects.filter(email__iexact=owner_email).first()
            if owner is None:
                owner = User.objects.create_user(owner_email, password=None, full_name=data["name"], role=Role.RESTAURANT_OWNER)
                owner.set_unusable_password()
                owner.save()
            elif owner.role == Role.CUSTOMER:
                owner.role = Role.RESTAURANT_OWNER
                owner.save(update_fields=["role"])
            status = Restaurant.Status.APPROVED  # admin-led onboarding (Amogh / Radhika)
        else:
            if not settings.FODEE_ALLOW_RESTAURANT_SELF_REGISTRATION:
                raise DomainError("Restaurant self-registration is disabled. Contact Fodee to be onboarded.", "self_registration_disabled")
            owner, status = request.user, Restaurant.Status.PENDING
            if owner.role == Role.CUSTOMER:
                owner.role = Role.RESTAURANT_OWNER
                owner.save(update_fields=["role"])
        r = Restaurant.objects.create(owner=owner, status=status, **data)
        AuditLog.record(request.user, "restaurant.created", r, {"status": status})
        return r


class RestaurantViewSet(RestaurantScopedViewSet):
    """Food joints. Public: approved only. Owners: their own. Admin: everything incl. approval workflow."""

    serializer_class = RestaurantSerializer
    queryset = Restaurant.objects.alive().select_related("owner").prefetch_related("branches__city")
    restaurant_path = "id"
    public_q = Q(status=Restaurant.Status.APPROVED, branches__is_active=True, branches__is_deleted=False)
    filterset_fields = {"category": ["exact"], "branches__city__slug": ["exact"], "status": ["exact"]}
    search_fields = ["name", "cuisine", "description"]
    lookup_field = "slug"

    def get_queryset(self):
        return super().get_queryset().distinct()

    def get_permissions(self):
        if self.action == "create":
            return [IsAuthenticated()]
        if self.action == "destroy" or self.action in ("approve", "reject", "suspend", "reactivate"):
            return [IsPlatformAdmin()]
        return super().get_permissions()

    def perform_update(self, serializer):
        from rest_framework.exceptions import PermissionDenied

        user = self.request.user
        if user.role == Role.RESTAURANT_STAFF:
            raise PermissionDenied("Only the owner or Fodee admin can edit the restaurant profile.")
        serializer.save()

    def perform_destroy(self, instance):
        instance.soft_delete()
        AuditLog.record(self.request.user, "restaurant.deleted", instance)

    def _transition(self, request, to_status, allowed_from, reason=""):
        r = self.get_object()
        if r.status not in allowed_from:
            raise DomainError(f"Cannot move a {r.status} restaurant to {to_status}.", "bad_transition")
        old, r.status = r.status, to_status
        r.rejection_reason = reason[:255]
        r.save(update_fields=["status", "rejection_reason", "updated_at"])
        AuditLog.record(request.user, f"restaurant.{to_status}", r, {"from": old, "reason": reason})
        notify(r.owner, f"{r.name} is now {to_status}", reason or f"Your food joint status changed from {old} to {to_status}.")
        return Response(self.get_serializer(r).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, slug=None):
        return self._transition(request, "approved", {"pending", "rejected"})

    @action(detail=True, methods=["post"])
    def reject(self, request, slug=None):
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            raise DomainError("A rejection reason is required.", "reason_required")
        return self._transition(request, "rejected", {"pending"}, reason)

    @action(detail=True, methods=["post"])
    def suspend(self, request, slug=None):
        return self._transition(request, "suspended", {"approved"}, (request.data.get("reason") or ""))

    @action(detail=True, methods=["post"])
    def reactivate(self, request, slug=None):
        return self._transition(request, "approved", {"suspended"})


class BranchViewSet(RestaurantScopedViewSet):
    serializer_class = BranchSerializer
    queryset = RestaurantBranch.objects.filter(is_deleted=False).select_related("city", "restaurant")
    restaurant_path = "restaurant"
    public_q = Q(is_active=True, restaurant__status=Restaurant.Status.APPROVED)
    filterset_fields = ["restaurant", "city", "is_active"]

    def perform_destroy(self, instance):
        instance.soft_delete()


class StaffSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(write_only=True)
    user_email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = RestaurantStaff
        fields = ["id", "restaurant", "email", "user_email", "is_active"]

    def validate_restaurant(self, restaurant):
        assert_can_manage_restaurant(self.context["request"].user, restaurant)
        return restaurant

    def create(self, data):
        email = data.pop("email")
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User.objects.create_user(email, password=None, full_name=email.split("@")[0], role=Role.RESTAURANT_STAFF)
            user.set_unusable_password()
            user.save()
        elif user.role == Role.CUSTOMER:
            user.role = Role.RESTAURANT_STAFF
            user.save(update_fields=["role"])
        staff, _ = RestaurantStaff.objects.update_or_create(restaurant=data["restaurant"], user=user, defaults={"is_active": True})
        return staff


class StaffViewSet(RestaurantScopedViewSet):
    serializer_class = StaffSerializer
    queryset = RestaurantStaff.objects.select_related("user")
    read_public = False
    restaurant_path = "restaurant"
    filterset_fields = ["restaurant"]

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
