from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from rest_framework import serializers
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.restaurants.models import Restaurant
from apps.system.models import AuditLog
from common.permissions import IsPlatformAdmin
from common.scoping import RestaurantScopedViewSet, assert_can_manage_branch
from common.validation import UniqueNameMixin

from .models import DiscountRule
from .services import currently_valid_offers


class DiscountRuleSerializer(UniqueNameMixin, serializers.ModelSerializer):
    unique_name_scope = ('branch',)
    unique_name_label = "discount"

    class Meta:
        model = DiscountRule
        fields = [
            "id", "branch", "name", "kind", "value_type", "value", "days_of_week", "start_date", "end_date",
            "start_time", "end_time", "min_bill_amount", "max_discount_amount", "student_only", "usage_limit",
            "per_customer_limit", "stackable", "priority", "is_active", "is_suspended", "terms",
        ]
        read_only_fields = ["is_suspended"]

    def validate_branch(self, branch):
        assert_can_manage_branch(self.context["request"].user, branch)
        return branch

    def validate(self, attrs):
        attrs = super().validate(attrs)
        checked = ("value_type", "value", "start_date", "end_date", "start_time", "end_time", "days_of_week", "kind")
        merged = {}
        for name in checked:
            if name in attrs:
                merged[name] = attrs[name]
            elif self.instance is not None:
                merged[name] = getattr(self.instance, name)
        probe = DiscountRule(**merged)  # model.clean() only looks at these fields
        try:
            probe.clean()
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.messages) from e
        if merged.get("kind") == DiscountRule.Kind.STUDENT:
            attrs["student_only"] = True
        return attrs


class DiscountRuleViewSet(RestaurantScopedViewSet):
    """Food joints define their own weekday / happy-hour / student offers. Admin can review and suspend."""

    serializer_class = DiscountRuleSerializer
    queryset = DiscountRule.objects.select_related("branch__restaurant", "branch__city")
    restaurant_path = "branch__restaurant"
    public_q = Q(is_active=True, is_suspended=False, branch__is_active=True,
                 branch__restaurant__status=Restaurant.Status.APPROVED)
    filterset_fields = ["branch", "kind", "is_active"]

    def get_permissions(self):
        if self.action in ("suspend", "unsuspend"):
            return [IsPlatformAdmin()]
        return super().get_permissions()

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def suspend(self, request, pk=None):
        rule = self.get_object()
        rule.is_suspended = True
        rule.save(update_fields=["is_suspended", "updated_at"])
        AuditLog.record(request.user, "discount.suspended", rule)
        return Response(self.get_serializer(rule).data)

    @action(detail=True, methods=["post"])
    def unsuspend(self, request, pk=None):
        rule = self.get_object()
        rule.is_suspended = False
        rule.save(update_fields=["is_suspended", "updated_at"])
        AuditLog.record(request.user, "discount.unsuspended", rule)
        return Response(self.get_serializer(rule).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def offers(request):
    """Public offers page: what is on, where, and when (in the restaurant's local time)."""
    from apps.locations.models import City

    city = None
    if slug := request.query_params.get("city"):
        city = City.objects.filter(slug=slug, is_active=True).first()
    kind = request.query_params.get("kind")
    data = []
    for r in currently_valid_offers(city):
        if kind and r.kind != kind:
            continue
        b = r.branch
        data.append({
            "id": r.id, "name": r.name, "kind": r.kind, "value_type": r.value_type, "value": str(r.value),
            "currency": b.city.currency_code, "days_of_week": r.days_of_week,
            "start_time": r.start_time, "end_time": r.end_time, "start_date": r.start_date, "end_date": r.end_date,
            "min_bill_amount": str(r.min_bill_amount), "student_only": r.student_only, "terms": r.terms,
            "restaurant": {"name": b.restaurant.name, "slug": b.restaurant.slug},
            "branch": {"id": b.id, "name": b.name, "city": b.city.slug},
        })
    return Response(data)
