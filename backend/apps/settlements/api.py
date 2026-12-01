from django.db import transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.notifications.services import notify
from apps.restaurants.models import Restaurant
from apps.system.models import AuditLog
from common.exceptions import DomainError
from common.permissions import IsFinanceOrAdmin, manageable_restaurant_ids
from common.scoping import is_restaurant_side

from .models import ServiceChargeRule, SettlementBatch, SettlementDetail
from .services import create_batch, restaurant_totals, set_batch_status


class ServiceChargeRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceChargeRule
        fields = ["id", "restaurant", "percentage", "fixed_amount", "basis", "currency", "effective_from", "is_active"]

    def validate(self, attrs):
        pct = attrs.get("percentage", getattr(self.instance, "percentage", 0))
        fixed = attrs.get("fixed_amount", getattr(self.instance, "fixed_amount", 0))
        if pct > 100:
            raise serializers.ValidationError({"percentage": "Cannot exceed 100."})
        if pct == 0 and fixed == 0:
            raise serializers.ValidationError("Set a percentage, a fixed amount, or both.")
        return attrs


class ServiceChargeRuleViewSet(viewsets.ModelViewSet):
    """Commission configuration (spec 8.7). Every change is audited; rules are deactivated, never deleted."""

    serializer_class = ServiceChargeRuleSerializer
    permission_classes = [IsFinanceOrAdmin]
    queryset = ServiceChargeRule.objects.all()
    filterset_fields = ["restaurant", "is_active"]

    @transaction.atomic
    def perform_create(self, serializer):
        # retire first so the "one active rule" database constraint is never violated
        vd = serializer.validated_data
        if vd.get("is_active", True):
            ServiceChargeRule.objects.filter(restaurant=vd.get("restaurant"), currency=vd.get("currency", ""), is_active=True).update(is_active=False)
        rule = serializer.save(created_by=self.request.user)
        AuditLog.record(self.request.user, "service_charge.created", rule, serializer.data)

    @transaction.atomic
    def perform_update(self, serializer):
        before = {k: str(getattr(serializer.instance, k)) for k in serializer.fields if hasattr(serializer.instance, k)}
        vd = serializer.validated_data
        if vd.get("is_active", serializer.instance.is_active):
            ServiceChargeRule.objects.filter(restaurant=vd.get("restaurant", serializer.instance.restaurant), currency=vd.get("currency", serializer.instance.currency),
                                             is_active=True).exclude(pk=serializer.instance.pk).update(is_active=False)
        rule = serializer.save()
        AuditLog.record(self.request.user, "service_charge.updated", rule, {"before": before, "after": serializer.data})

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        AuditLog.record(self.request.user, "service_charge.deactivated", instance)


class SettlementDetailSerializer(serializers.ModelSerializer):
    restaurant_name = serializers.CharField(source="restaurant.name", read_only=True)
    bill_number = serializers.CharField(source="payment.bill.bill_number", read_only=True)

    class Meta:
        model = SettlementDetail
        fields = [
            "id", "restaurant", "restaurant_name", "branch", "bill_number", "entry_type", "currency",
            "gross_amount", "fodee_fee", "restaurant_payable", "batch", "created_at",
        ]
        read_only_fields = fields


class SettlementBatchSerializer(serializers.ModelSerializer):
    restaurant_name = serializers.CharField(source="restaurant.name", read_only=True)

    class Meta:
        model = SettlementBatch
        fields = ["id", "restaurant", "restaurant_name", "currency", "total_payable", "status", "payout_reference", "failure_reason", "created_at"]
        read_only_fields = fields


def _scope(qs, user, path):
    ids = manageable_restaurant_ids(user)
    return qs if ids is None else qs.filter(**{f"{path}__in": ids})


class SettlementDetailViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = SettlementDetailSerializer
    permission_classes = [IsAuthenticated]
    queryset = SettlementDetail.objects.select_related("restaurant", "payment__bill")
    filterset_fields = ["restaurant", "entry_type", "batch"]

    def get_queryset(self):
        if not (is_restaurant_side(self.request.user) or self.request.user.role == "finance_manager"):
            return self.queryset.none()
        if self.request.user.role == "finance_manager":
            return self.queryset
        return _scope(super().get_queryset(), self.request.user, "restaurant_id")


class SettlementBatchViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = SettlementBatchSerializer
    permission_classes = [IsAuthenticated]
    queryset = SettlementBatch.objects.select_related("restaurant")
    filterset_fields = ["restaurant", "status"]

    def get_queryset(self):
        user = self.request.user
        if user.role == "finance_manager":
            return self.queryset
        if not is_restaurant_side(user):
            return self.queryset.none()
        return _scope(super().get_queryset(), user, "restaurant_id")

    @action(detail=False, methods=["post"], permission_classes=[IsFinanceOrAdmin])
    def generate(self, request):
        restaurant = Restaurant.objects.filter(pk=request.data.get("restaurant")).first()
        if not restaurant:
            raise DomainError("Restaurant not found.", "not_found")
        return Response(self.get_serializer(create_batch(restaurant, request.user)).data, status=201)

    @action(detail=True, methods=["post"], permission_classes=[IsFinanceOrAdmin])
    def transition(self, request, pk=None):
        batch = set_batch_status(
            self.get_object(), request.data.get("status", ""), request.user,
            request.data.get("payout_reference", ""), request.data.get("failure_reason", ""),
        )
        notify(batch.restaurant.owner, f"Payout {batch.status.replace('_', ' ')}", f"Your settlement batch of {batch.currency} {batch.total_payable} is now {batch.status}.")
        return Response(self.get_serializer(batch).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def summary(request):
    if not (is_restaurant_side(request.user) or request.user.role == "finance_manager"):
        raise DomainError("Not available.", "forbidden")
    ids = None if request.user.role == "finance_manager" else manageable_restaurant_ids(request.user)
    return Response(restaurant_totals(ids))
