import json
import time

from django.conf import settings
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.billing.models import Bill
from apps.system.models import Role
from common.exceptions import DomainError
from common.permissions import IsFinanceOrAdmin, manageable_restaurant_ids
from common.scoping import is_restaurant_side

from .gateways import MockGateway
from .models import PaymentRefund, PaymentTransaction
from .services import create_refund, initiate_payment, process_webhook


class PaymentSerializer(serializers.ModelSerializer):
    bill_number = serializers.CharField(source="bill.bill_number", read_only=True)
    restaurant = serializers.CharField(source="bill.branch.restaurant.name", read_only=True)
    discount_total = serializers.DecimalField(source="bill.discount_total", max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = PaymentTransaction
        fields = [
            "id", "bill", "bill_number", "restaurant", "provider", "provider_reference", "amount", "currency",
            "checkout_url", "checkout_data", "discount_total", "status", "refunded_amount", "completed_at", "created_at",
        ]
        read_only_fields = fields


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentRefund
        fields = ["id", "payment", "amount", "currency", "reason", "status", "created_at"]
        read_only_fields = fields


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated]
    queryset = PaymentTransaction.objects.select_related("bill__branch__restaurant")
    filterset_fields = ["status"]
    action_throttle_scopes = {"checkout": "payments", "refund": "payments", "simulate": "payments"}

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if is_restaurant_side(user):
            ids = manageable_restaurant_ids(user)
            return qs if ids is None else qs.filter(bill__branch__restaurant_id__in=ids)
        return qs.filter(customer=user)

    @action(detail=False, methods=["post"])
    def checkout(self, request):
        """Start a payment for a priced bill. Requires an Idempotency-Key header."""
        if request.user.role != Role.CUSTOMER:
            raise DomainError("Only customers can pay bills.", "forbidden")
        bill = Bill.objects.filter(pk=request.data.get("bill"), customer=request.user).first()
        if not bill:
            return Response({"error": {"code": "not_found", "message": "Bill not found."}}, status=404)
        payment = initiate_payment(bill, request.user, request.headers.get("Idempotency-Key", ""))
        return Response(PaymentSerializer(payment).data, status=201)

    @action(detail=True, methods=["post"], permission_classes=[IsFinanceOrAdmin])
    def refund(self, request, pk=None):
        refund = create_refund(
            self.get_object(), request.data.get("amount", 0), request.data.get("reason", ""), request.user,
            request.headers.get("Idempotency-Key", ""),
        )
        return Response(RefundSerializer(refund).data, status=201)

    @action(detail=True, methods=["post"])
    def simulate(self, request, pk=None):
        """Local/dev only: sends a correctly signed mock-gateway webhook for this payment."""
        if not settings.DEBUG or not settings.FODEE_ENABLE_MOCK_SIMULATOR:
            return Response({"error": {"code": "disabled", "message": "Simulator is disabled."}}, status=404)
        payment = self.get_object()
        if payment.provider != "mock" or payment.customer_id != request.user.id:
            raise DomainError("Only your own mock payments can be simulated.", "forbidden")
        outcome = request.data.get("outcome", "succeeded")
        body = json.dumps({
            "event_id": f"evt_{payment.id}_{int(time.time() * 1000)}",
            "type": "payment.succeeded" if outcome == "succeeded" else "payment.failed",
            "provider_reference": payment.provider_reference,
            "amount": str(payment.amount), "currency": payment.currency,
        }).encode()
        return Response(process_webhook("mock", body, MockGateway.sign(body)))


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def webhook(request, provider):
    """Provider callback. Authenticated only by signature, never by session or JWT."""
    signature_header = {
        "stripe": "Stripe-Signature",
        "razorpay": "X-Razorpay-Signature",
    }.get(provider, "X-Fodee-Signature")
    result = process_webhook(
        provider,
        request.body,
        request.headers.get(signature_header, ""),
        request.headers.get("X-Razorpay-Event-Id", ""),
    )
    return Response(result)
