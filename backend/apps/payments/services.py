import hashlib
import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.billing.models import Bill
from apps.discounts.models import DiscountUsage
from apps.notifications.services import money, notify
from apps.settlements.services import record_payment_settlement, record_refund_adjustment
from apps.system.models import AuditLog
from common.exceptions import DomainError
from common.money import D, q

from .gateways import get_gateway
from .models import PaymentRefund, PaymentTransaction, PaymentWebhookEvent

T = PaymentTransaction.Status


def initiate_payment(bill: Bill, customer, idempotency_key: str) -> PaymentTransaction:
    """Create (or replay) a payment for a priced bill. Safe to call twice with the same key."""
    if not idempotency_key:
        raise DomainError("An Idempotency-Key is required.", "idempotency_required")

    with transaction.atomic():
        existing = PaymentTransaction.objects.select_for_update().filter(idempotency_key=idempotency_key).first()
        if existing:
            if existing.bill_id != bill.id or existing.customer_id != customer.id:
                raise DomainError("Idempotency key was already used for a different request.", "idempotency_conflict")
            if not existing.provider_reference.startswith("pending_"):
                return existing
            payment = existing
        else:
            bill = Bill.objects.select_for_update().select_related("branch__city").get(pk=bill.pk)
            existing = PaymentTransaction.objects.select_for_update().filter(idempotency_key=idempotency_key).first()
            if existing:
                if existing.bill_id != bill.id or existing.customer_id != customer.id:
                    raise DomainError("Idempotency key was already used for a different request.", "idempotency_conflict")
                if not existing.provider_reference.startswith("pending_"):
                    return existing
                payment = existing
            else:
                if bill.status != Bill.Status.PRICED:
                    raise DomainError("Bill must be priced before payment." if bill.status == Bill.Status.OPEN else "Bill is not payable.", "bill_not_payable")
                if bill.customer_id != customer.id:
                    raise DomainError("This bill belongs to another customer.", "bill_claimed")
                if bill.payments.filter(status__in=[T.SUCCESSFUL, T.PARTIALLY_REFUNDED, T.REFUNDED]).exists():
                    raise DomainError("This bill has already been paid.", "already_paid")
                in_flight = bill.payments.filter(status__in=[T.INITIATED, T.PENDING]).first()
                if in_flight:
                    if in_flight.provider_reference.startswith("pending_"):
                        raise DomainError("Payment checkout is still being prepared. Retry shortly.", "payment_in_progress")
                    return in_flight

                try:
                    payment = PaymentTransaction.objects.create(
                        bill=bill, customer=customer, provider=bill.branch.city.payment_provider,
                        provider_reference=f"pending_{uuid.uuid4().hex}", idempotency_key=idempotency_key,
                        amount=bill.total_payable, currency=bill.currency, status=T.INITIATED,
                    )
                except IntegrityError:
                    raise DomainError("Duplicate payment request.", "duplicate_payment") from None

    bill = Bill.objects.get(pk=payment.bill_id)
    gateway = get_gateway(payment.provider)
    provider_key = hashlib.sha256(f"payment:{payment.id}:{idempotency_key}".encode()).hexdigest()
    intent = gateway.create_intent(
        payment.amount,
        payment.currency,
        {
            "payment_id": payment.id,
            "bill_number": bill.bill_number,
            "customer_name": customer.full_name,
            "customer_email": customer.email,
        },
        idempotency_key=provider_key,
    )
    if not intent.reference:
        raise DomainError("Payment provider returned no checkout reference.", "provider_error")

    with transaction.atomic():
        payment = PaymentTransaction.objects.select_for_update().get(pk=payment.pk)
        if payment.provider_reference.startswith("pending_"):
            payment.provider_reference = intent.reference
            payment.checkout_url = intent.checkout_url
            payment.checkout_data = intent.checkout_data
            payment.status = T.PENDING
            payment.save(update_fields=[
                "provider_reference", "checkout_url", "checkout_data", "status", "updated_at",
            ])
    return payment


def process_webhook(provider: str, raw_body: bytes, signature: str, event_id="") -> dict:
    """The only path that can confirm a payment. Verified, idempotent, amount-checked."""
    gateway = get_gateway(provider)
    payload = gateway.parse_webhook(raw_body, signature, event_id)
    event_id = payload["event_id"]
    event_type = payload["event_type"]
    reference = payload["provider_reference"]
    provider_payment_reference = payload.get("provider_payment_reference", "")
    refund_reference = payload.get("refund_reference", "")
    is_refund_event = event_type.startswith("refund.")
    if not event_id or not (reference or (is_refund_event and provider_payment_reference and refund_reference)):
        raise DomainError("Webhook is missing its event or payment reference.", "bad_payload")

    with transaction.atomic():
        event, created = PaymentWebhookEvent.objects.get_or_create(
            provider=provider, event_id=event_id, defaults={"event_type": event_type, "payload": payload}
        )
        if not created and event.processed:
            return {"status": "duplicate", "event_id": event_id}

        payments = PaymentTransaction.objects.select_for_update().select_related("bill__branch__restaurant").filter(
            provider=provider,
        )
        payment = payments.filter(
            provider_payment_reference=provider_payment_reference
        ).first() if is_refund_event else payments.filter(provider_reference=reference).first()
        if payment is None:
            event.processed, event.outcome = True, "unknown payment reference"
            event.save()
            raise DomainError("Unknown payment reference.", "unknown_payment")

        if provider_payment_reference and payment.provider_payment_reference != provider_payment_reference:
            payment.provider_payment_reference = provider_payment_reference
            payment.save(update_fields=["provider_payment_reference", "updated_at"])

        if event_type == "payment.succeeded":
            if q(D(payload.get("amount", "-1"))) != payment.amount or payload.get("currency") != payment.currency:
                event.processed, event.outcome = True, "amount or currency mismatch"
                event.save()
                AuditLog.record(None, "payment.mismatch", payment, {"payload": payload})
                raise DomainError("Webhook amount does not match the payment.", "amount_mismatch")
            if payment.status in (T.PENDING, T.INITIATED):
                payment.status, payment.completed_at = T.SUCCESSFUL, timezone.now()
                payment.save(update_fields=["status", "completed_at", "updated_at"])
                bill = payment.bill
                bill.status, bill.paid_at = Bill.Status.PAID, payment.completed_at
                bill.save(update_fields=["status", "paid_at", "updated_at"])
                for bd in bill.discounts.exclude(rule__isnull=True):
                    DiscountUsage.objects.get_or_create(rule_id=bd.rule_id, bill=bill, defaults={"customer": bill.customer, "amount": bd.amount})
                record_payment_settlement(payment)
                _notify_paid(payment, bill)
            outcome = "succeeded"
        elif event_type == "payment.failed":
            if payment.status in (T.PENDING, T.INITIATED):
                payment.status = T.FAILED
                payment.failure_reason = str(payload.get("reason", ""))[:255]
                payment.save(update_fields=["status", "failure_reason", "updated_at"])
            outcome = "failed"
        elif is_refund_event:
            refund = PaymentRefund.objects.select_for_update().filter(
                payment=payment, provider_reference=refund_reference,
            ).first()
            if refund is None:
                event.processed, event.outcome = True, "unknown refund reference"
                event.save()
                raise DomainError("Unknown refund reference.", "unknown_refund")
            if (
                q(D(payload.get("amount", "-1"))) != refund.amount
                or payload.get("currency") != refund.currency
            ):
                event.processed, event.outcome = True, "refund amount or currency mismatch"
                event.save()
                AuditLog.record(None, "refund.mismatch", refund, {"payload": payload})
                raise DomainError("Webhook refund amount does not match the refund.", "amount_mismatch")
            status = {
                "refund.succeeded": PaymentRefund.Status.SUCCEEDED,
                "refund.failed": PaymentRefund.Status.FAILED,
            }.get(event_type, PaymentRefund.Status.PENDING)
            _update_refund_status(payment, refund, status)
            outcome = refund.status
        else:
            outcome = "ignored"
        event.processed, event.outcome = True, outcome
        event.save()
    return {"status": outcome, "event_id": event_id}


@transaction.atomic
def create_refund(payment: PaymentTransaction, amount, reason="", requested_by=None, idempotency_key="") -> PaymentRefund:
    idempotency_key = (idempotency_key or "").strip()
    if not idempotency_key:
        raise DomainError("An Idempotency-Key is required for refunds.", "idempotency_required")
    if len(idempotency_key) > 128:
        raise DomainError("Idempotency-Key must be 128 characters or fewer.", "bad_idempotency_key")

    amount = q(amount)
    reason = (reason or "")[:255]
    existing = _get_idempotent_refund(payment.pk, idempotency_key, amount, reason, requested_by)
    if existing:
        return existing

    payment = PaymentTransaction.objects.select_for_update().get(pk=payment.pk)
    existing = _get_idempotent_refund(payment.pk, idempotency_key, amount, reason, requested_by)
    if existing:
        return existing

    if payment.status not in (T.SUCCESSFUL, T.PARTIALLY_REFUNDED):
        raise DomainError("Only successful payments can be refunded.", "not_refundable")
    if amount <= 0:
        raise DomainError("Refund amount must be positive.", "bad_amount")
    pending_amount = sum(
        payment.refunds.filter(status=PaymentRefund.Status.PENDING).values_list("amount", flat=True),
        D("0"),
    )
    if amount > q(payment.amount - payment.refunded_amount - pending_amount):
        raise DomainError("Refund exceeds the remaining refundable amount.", "refund_too_large")

    gateway = get_gateway(payment.provider)
    provider_key = hashlib.sha256(f"{payment.id}:{idempotency_key}".encode()).hexdigest()
    gateway_refund = gateway.refund(
        payment.provider_reference,
        payment.provider_payment_reference,
        amount,
        payment.currency,
        provider_key,
    )
    refund = PaymentRefund.objects.create(
        payment=payment, amount=amount, currency=payment.currency, reason=reason, idempotency_key=idempotency_key,
        status=PaymentRefund.Status.PENDING, requested_by=requested_by, provider_reference=gateway_refund.reference,
    )
    _update_refund_status(payment, refund, gateway_refund.status)
    AuditLog.record(requested_by, "payment.refund", payment, {"amount": str(amount), "reason": reason})
    return refund


def _update_refund_status(payment, refund, status):
    if refund.status != PaymentRefund.Status.PENDING or status == PaymentRefund.Status.PENDING:
        return
    refund.status = status
    refund.save(update_fields=["status", "updated_at"])
    if status != PaymentRefund.Status.SUCCEEDED:
        return

    payment.refunded_amount = q(payment.refunded_amount + refund.amount)
    payment.status = T.REFUNDED if payment.refunded_amount >= payment.amount else T.PARTIALLY_REFUNDED
    payment.save(update_fields=["refunded_amount", "status", "updated_at"])
    record_refund_adjustment(refund)
    notify(
        payment.bill.customer,
        "Refund issued",
        f"{money(refund.amount, payment.currency)} was refunded for bill {payment.bill.bill_number}.",
    )


def _get_idempotent_refund(payment_id, idempotency_key, amount, reason, requested_by):
    existing = PaymentRefund.objects.filter(payment_id=payment_id, idempotency_key=idempotency_key).first()
    if existing and (
        existing.amount != amount
        or existing.reason != reason
        or existing.requested_by_id != getattr(requested_by, "pk", None)
    ):
        raise DomainError("Idempotency key was already used for a different refund.", "idempotency_conflict")
    return existing


def _notify_paid(payment, bill) -> None:
    restaurant = bill.branch.restaurant
    saved = money(bill.discount_total, payment.currency)
    notify(bill.customer, "Payment confirmed",
           f"You paid {money(payment.amount, payment.currency)} at {restaurant.name} (bill {bill.bill_number}) and saved {saved}.")
    notify(restaurant.owner, "New paid bill",
           f"Bill {bill.bill_number} was paid: {money(payment.amount, payment.currency)} at {bill.branch.name}.")
