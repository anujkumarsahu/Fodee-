from django.db.models import Q
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.billing.api import BillSerializer
from apps.billing.models import Bill
from apps.system.models import Role
from common.exceptions import DomainError
from common.scoping import RestaurantScopedViewSet, assert_can_manage_branch

from .models import DiningSession, QRCode, RestaurantTable


class TableSerializer(serializers.ModelSerializer):
    class Meta:
        model = RestaurantTable
        fields = ["id", "branch", "label", "is_active"]

    def validate_branch(self, branch):
        assert_can_manage_branch(self.context["request"].user, branch)
        return branch


class QRCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = QRCode
        fields = ["id", "branch", "table", "token", "is_active"]
        read_only_fields = ["token"]

    def validate(self, attrs):
        assert_can_manage_branch(self.context["request"].user, attrs["branch"])
        if attrs.get("is_active", True):
            clash = QRCode.objects.filter(branch=attrs["branch"], table=attrs.get("table"), is_active=True)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError("This table already has an active QR code. Deactivate it first.")
        t = attrs.get("table")
        if t and t.branch_id != attrs["branch"].id:
            raise serializers.ValidationError({"table": "Table belongs to a different branch."})
        return attrs


class TableViewSet(RestaurantScopedViewSet):
    serializer_class = TableSerializer
    queryset = RestaurantTable.objects.select_related("branch__restaurant")
    restaurant_path = "branch__restaurant"
    read_public = False
    filterset_fields = ["branch"]


class QRCodeViewSet(RestaurantScopedViewSet):
    serializer_class = QRCodeSerializer
    queryset = QRCode.objects.select_related("branch__restaurant", "table")
    restaurant_path = "branch__restaurant"
    read_public = False
    filterset_fields = ["branch", "table"]


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def scan(request):
    """Scanning identifies the branch/table and opens a dining session. It is NOT proof of payment."""
    if request.user.role != Role.CUSTOMER:
        raise DomainError("Only customers can scan to dine.", "forbidden")
    qr = QRCode.objects.select_related("branch__restaurant", "branch__city", "table").filter(
        token=request.data.get("token", ""), is_active=True
    ).first()
    if not qr or not qr.branch.is_public:
        return Response({"error": {"code": "invalid_qr", "message": "This QR code is not valid."}}, status=404)
    session = DiningSession.objects.filter(qr_code=qr, customer=request.user, status=DiningSession.Status.ACTIVE).first() \
        or DiningSession.objects.create(qr_code=qr, customer=request.user)  # scanning twice resumes the same session
    bills = Bill.objects.filter(branch=qr.branch, status__in=[Bill.Status.OPEN, Bill.Status.PRICED]).filter(
        Q(customer__isnull=True) | Q(customer=request.user)
    )
    if qr.table_id:
        bills = bills.filter(table=qr.table)
    return Response({
        "session": session.id,
        "restaurant": qr.branch.restaurant.name,
        "branch": {"id": qr.branch.id, "name": qr.branch.name},
        "table": qr.table.label if qr.table_id else None,
        "open_bills": BillSerializer(bills[:5], many=True).data,
    })
