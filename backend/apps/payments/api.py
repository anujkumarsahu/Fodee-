import hmac
import json
import time

from django.conf import settings
from django.core.cache import cache
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.billing.models import Bill
from apps.system.models import Role
from common.exceptions import DomainError
from common.permissions import IsFinanceOrAdmin, manageable_restaurant_ids
from common.scoping import is_restaurant_side

from .gateways import GATEWAYS, MockGateway
from .models import Dispute, PaymentRefund, PaymentTransaction
from .services import (
    create_refund,
    decide_refund,
    initiate_payment,
    open_dispute,
    process_webhook,
    reconcile_pending,
    refresh_payment,
    resolve_dispute,
    submit_dispute_evidence,
)


class PaymentSerializer(serializers.ModelSerializer):
    bill_number = serializers.CharField(source="bill.bill_number", read_only=True)
    restaurant = serializers.CharField(source="bill.branch.restaurant.name", read_only=True)
    discount_total = serializers.DecimalField(source="bill.discount_total", max_digits=12, decimal_places=2, read_only=True)

    checkout = serializers.SerializerMethodField()

    def get_checkout(self, obj):
        # Only what the browser needs to continue, and only while payment is still open. Never secrets.
        return obj.checkout_data if obj.status == "pending" else {}

    class Meta:
        model = PaymentTransaction
        fields = [
            "id", "bill", "bill_number", "restaurant", "provider", "provider_reference", "amount", "currency",
            "discount_total", "status", "refunded_amount", "completed_at", "created_at", "checkout_url", "checkout",
        ]
        read_only_fields = fields


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentRefund
        fields = ["id", "payment", "amount", "currency", "reason", "status", "requested_by", "approved_by", "decision_note", "created_at"]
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

    def retrieve(self, request, *args, **kwargs):
        """Customers poll this after paying. If the provider's webhook is late, check with the provider ourselves
        (at most once per 15 seconds per payment, so polling cannot hammer the provider)."""
        payment = self.get_object()
        if payment.status in ("pending", "initiated") and cache.add(f"pay-refresh:{payment.pk}", 1, 15):
            payment = refresh_payment(payment)
        return Response(self.get_serializer(payment).data)

    @action(detail=False, methods=["post"])
    def checkout(self, request):
        """Start a payment for a priced bill. Requires an Idempotency-Key header."""
        if request.user.role != Role.CUSTOMER:
            raise DomainError("Only customers can pay bills.", "forbidden")
        bill = Bill.objects.filter(pk=request.data.get("bill"), customer=request.user).first()
        if not bill:
            return Response({"error": {"code": "not_found", "message": "Bill not found."}}, status=404)
        payment = initiate_payment(bill, request.user, request.headers.get("Idempotency-Key", ""))
        data = PaymentSerializer(payment).data
        if not data["checkout_url"]:
            data["checkout_url"] = ""
        return Response(data, status=201)

    @action(detail=True, methods=["post"], permission_classes=[IsFinanceOrAdmin])
    def refund(self, request, pk=None):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key:
            raise DomainError("An Idempotency-Key header is required to refund.", "idempotency_required")
        refund = create_refund(self.get_object(), request.data.get("amount", 0), request.data.get("reason", ""), request.user, key[:128])
        return Response(RefundSerializer(refund).data, status=201)

    @action(detail=True, methods=["get"])
    def receipt(self, request, pk=None):
        """Fodee payment receipt (SRS 7). Only for confirmed payments; it is not a tax invoice."""
        p = self.get_object()
        if p.status not in ("successful", "partially_refunded", "refunded", "disputed"):
            raise DomainError("A receipt is available once the payment is confirmed.", "no_receipt")
        b = p.bill
        r = b.branch.restaurant
        return Response({
            "receipt_number": f"RC-{p.id:08d}", "issued_at": p.completed_at, "document_type": "Fodee payment receipt",
            "issuer": {"name": "Fodee", "role": "Payment facilitator for the dining bill below"},
            "seller": {"restaurant": r.name, "legal_name": r.legal_name or r.name, "branch": b.branch.name, "address": b.branch.address},
            "bill": {"bill_number": b.bill_number, "created_at": b.created_at, "currency": b.currency,
                     "items": [{"name": i.name, "quantity": i.quantity, "unit_price": str(i.unit_price), "line_total": str(i.line_total)} for i in b.items.all()],
                     "discounts": [{"name": d.rule_name, "amount": str(d.amount)} for d in b.discounts.all()],
                     "subtotal": str(b.subtotal), "discount_total": str(b.discount_total), "tax_rate_percent": str(b.tax_rate_percent),
                     "tax_total": str(b.tax_total), "total_payable": str(b.total_payable)},
            "payment": {"id": p.id, "provider": p.provider, "provider_reference": p.provider_reference, "amount": str(p.amount),
                        "refunded_amount": str(p.refunded_amount), "status": p.status},
            "notice": "This is a Fodee payment receipt. It is not a tax invoice. The restaurant is responsible for any tax invoice for this sale.",
        })

    @action(detail=True, methods=["post"])
    def simulate(self, request, pk=None):
        """Local/dev only: sends a correctly signed mock-gateway webhook for this payment."""
        if not settings.FODEE_ENABLE_MOCK_SIMULATOR:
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


class DisputeSerializer(serializers.ModelSerializer):
    bill_number = serializers.CharField(source="payment.bill.bill_number", read_only=True)

    class Meta:
        model = Dispute
        fields = ["id", "payment", "bill_number", "status", "amount", "currency", "reason", "evidence_due_at", "evidence_notes", "resolved_at", "created_at"]
        read_only_fields = fields


class RefundApprovalViewSet(viewsets.ReadOnlyModelViewSet):
    """Finance second-approver queue for large refunds."""

    serializer_class = RefundSerializer
    permission_classes = [IsFinanceOrAdmin]
    queryset = PaymentRefund.objects.select_related("payment").order_by("-created_at", "-id")
    filterset_fields = ["status"]

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return Response(RefundSerializer(decide_refund(self.get_object(), request.user, True, request.data.get("note", ""))).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return Response(RefundSerializer(decide_refund(self.get_object(), request.user, False, request.data.get("note", ""))).data)


class DisputeViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DisputeSerializer
    permission_classes = [IsFinanceOrAdmin]
    queryset = Dispute.objects.select_related("payment__bill")
    filterset_fields = ["status"]

    def create(self, request):
        payment = PaymentTransaction.objects.filter(pk=request.data.get("payment")).first()
        if not payment:
            return Response({"error": {"code": "not_found", "message": "Payment not found."}}, status=404)
        d = open_dispute(payment, request.data.get("reason", ""), request.user, request.data.get("amount") or None, request.data.get("provider_reference", ""))
        return Response(DisputeSerializer(d).data, status=201)

    @action(detail=True, methods=["post"])
    def evidence(self, request, pk=None):
        return Response(DisputeSerializer(submit_dispute_evidence(self.get_object(), request.data.get("notes", ""), request.user)).data)

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        outcome = request.data.get("outcome")
        if outcome not in ("won", "lost"):
            raise DomainError("Outcome must be won or lost.", "bad_outcome")
        return Response(DisputeSerializer(resolve_dispute(self.get_object(), outcome == "won", request.user)).data)


MAX_WEBHOOK_BYTES = 256 * 1024


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])  # signature check is a cheap HMAC; per-IP throttling would only delay genuine provider retries
def webhook(request, provider):
    """Provider callback. Authenticated only by signature, never by session or JWT."""
    cls = GATEWAYS.get(provider)
    if cls is None:
        raise DomainError("Unknown payment provider.", "unknown_provider")
    if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_WEBHOOK_BYTES:
        return Response({"error": {"code": "too_large", "message": "Payload too large."}}, status=413)
    result = process_webhook(provider, request.body, request.headers.get(cls.signature_header, ""), request.headers)
    return Response(result)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def reconcile(request):
    """Called by a scheduler (Render cron, cron-job.org, GitHub Actions) to settle payments whose webhook never arrived.
    Disabled unless FODEE_CRON_SECRET is set; the secret is compared in constant time."""
    secret = settings.FODEE_CRON_SECRET
    given = request.headers.get("X-Cron-Secret", "")
    if not secret or not hmac.compare_digest(secret.encode(), given.encode()):
        return Response({"error": {"code": "forbidden", "message": "Not allowed."}}, status=403)
    return Response(reconcile_pending())
