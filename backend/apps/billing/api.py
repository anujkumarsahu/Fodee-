from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.dining.models import RestaurantTable
from apps.restaurants.models import RestaurantBranch
from apps.system.models import Role
from common.exceptions import DomainError
from common.permissions import manageable_restaurant_ids
from common.scoping import assert_can_manage_branch, is_restaurant_side

from .models import Bill, BillDiscount, BillItem
from .services import cancel_bill, create_bill, price_bill, recent_identical_bill, reissue_bill


class BillItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillItem
        fields = ["id", "name", "quantity", "unit_price", "line_total", "menu_item"]


class BillDiscountSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillDiscount
        fields = ["rule_name", "kind", "amount", "sequence"]


class BillSerializer(serializers.ModelSerializer):
    items = BillItemSerializer(many=True, read_only=True)
    discounts = BillDiscountSerializer(many=True, read_only=True)
    restaurant_name = serializers.CharField(source="branch.restaurant.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    lifecycle = serializers.CharField(read_only=True)
    share_path = serializers.SerializerMethodField()

    def get_share_path(self, obj):
        return f"/pay/{obj.public_token}"

    class Meta:
        model = Bill
        fields = [
            "lifecycle", "share_path", "expires_at", "void_reason", "id", "bill_number", "branch", "branch_name", "restaurant_name", "table", "status", "currency",
            "subtotal", "discount_total", "discounted_subtotal", "tax_rate_percent", "tax_total",
            "total_payable", "items", "discounts", "priced_at", "paid_at", "created_at",
        ]
        read_only_fields = fields


class BillCreateSerializer(serializers.Serializer):
    branch = serializers.PrimaryKeyRelatedField(queryset=RestaurantBranch.objects.filter(is_deleted=False))
    table = serializers.PrimaryKeyRelatedField(queryset=RestaurantTable.objects.all(), required=False, allow_null=True)
    items = serializers.ListField(child=serializers.DictField(), allow_empty=False)

    def validate(self, attrs):
        assert_can_manage_branch(self.context["request"].user, attrs["branch"])
        table = attrs.get("table")
        if table and table.branch_id != attrs["branch"].id:
            raise serializers.ValidationError({"table": "Table belongs to a different branch."})
        return attrs


class BillViewSet(viewsets.ReadOnlyModelViewSet):
    """Restaurants create bills; customers claim, price and pay them."""

    serializer_class = BillSerializer
    permission_classes = [IsAuthenticated]
    queryset = Bill.objects.select_related("branch__restaurant", "branch__city").prefetch_related("items", "discounts")
    filterset_fields = ["status", "branch"]
    search_fields = ["bill_number"]

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if is_restaurant_side(user):
            ids = manageable_restaurant_ids(user)
            return qs if ids is None else qs.filter(branch__restaurant_id__in=ids)
        return qs.filter(customer=user)

    def create(self, request):
        if not is_restaurant_side(request.user):
            raise DomainError("Only restaurant staff create bills.", "forbidden")
        ser = BillCreateSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        existing = recent_identical_bill(request.user, d["branch"], d["items"], d.get("table"))
        if existing:  # double-click or retry: hand back the bill that was just made instead of creating a twin
            return Response(BillSerializer(existing).data, status=status.HTTP_200_OK)
        bill = create_bill(d["branch"], d["items"], created_by=request.user, table=d.get("table"))
        return Response(BillSerializer(bill).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def lookup(self, request):
        """Customer finds the bill printed/shown at the table by its number."""
        if request.user.role != Role.CUSTOMER:
            raise DomainError("Only customers can look up bills to pay.", "forbidden")
        bill = Bill.objects.filter(bill_number=(request.query_params.get("number") or "").strip().upper()).first()
        if not bill or bill.status in (Bill.Status.CANCELLED,) or (bill.customer_id and bill.customer_id != request.user.id):
            return Response({"error": {"code": "not_found", "message": "Bill not found."}}, status=404)
        return Response(BillSerializer(bill.expire_if_needed()).data)

    @action(detail=True, methods=["post"])
    def reissue(self, request, pk=None):
        """Restaurant issues a fresh link (and expiry) for an unpaid bill; the old link stops working."""
        if not is_restaurant_side(request.user):
            raise DomainError("Only restaurant staff can reissue bills.", "forbidden")
        return Response(BillSerializer(reissue_bill(self.get_object(), by=request.user)).data)

    @action(detail=True, methods=["post"])
    def price(self, request, pk=None):
        """Claim the bill and run the central discount engine for this customer."""
        if request.user.role != Role.CUSTOMER:
            raise DomainError("Only customers can price a bill for payment.", "forbidden")
        bill = Bill.objects.filter(pk=pk).first()
        if not bill or (bill.customer_id and bill.customer_id != request.user.id):
            return Response({"error": {"code": "not_found", "message": "Bill not found."}}, status=404)
        return Response(BillSerializer(price_bill(bill, request.user)).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        if not is_restaurant_side(request.user):
            raise DomainError("Only restaurant staff can cancel bills.", "forbidden")
        reason = str(request.data.get("reason", "")).strip()
        return Response(BillSerializer(cancel_bill(self.get_object(), by=request.user, reason=reason)).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def shared_bill(request, token):
    """Customer opens the secure QR/link the restaurant shared. Unknown, revoked or voided links all look the same."""
    if request.user.role != Role.CUSTOMER:
        raise DomainError("Only customers can open a bill to pay.", "forbidden")
    bill = Bill.objects.filter(public_token=token).first()
    if not bill or bill.status == Bill.Status.CANCELLED or (bill.customer_id and bill.customer_id != request.user.id):
        return Response({"error": {"code": "not_found", "message": "Bill not found."}}, status=404)
    return Response(BillSerializer(bill.expire_if_needed()).data)
