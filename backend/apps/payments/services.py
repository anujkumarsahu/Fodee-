import json
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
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
from .models import Dispute, PaymentRefund, PaymentTransaction, PaymentWebhookEvent

T = PaymentTransaction.Status


def initiate_payment(bill: Bill, customer, idempotency_key: str) -> PaymentTransaction:
    """Create (or replay) a payment attempt for a priced bill, then start the provider's hosted checkout.

    The attempt row is committed BEFORE the provider is called, so a transient provider failure keeps the attempt:
    retrying the same request (same Idempotency-Key) reuses it and only finishes starting checkout."""
    if not idempotency_key:
        raise DomainError("An Idempotency-Key is required.", "idempotency_required")
    payment = _get_or_create_attempt(bill, customer, idempotency_key)
    return _ensure_checkout(payment, customer)


@transaction.atomic
def _get_or_create_attempt(bill, customer, idempotency_key) -> PaymentTransaction:
    existing = PaymentTransaction.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        if existing.bill_id != bill.id or existing.customer_id != customer.id:
            raise DomainError("Idempotency key was already used for a different request.", "idempotency_conflict")
        return existing

    bill = Bill.objects.select_for_update(of=("self",)).select_related("branch__city").get(pk=bill.pk)
    bill.expire_if_needed()
    if bill.status == Bill.Status.EXPIRED:
        raise DomainError("This bill has expired. Ask the restaurant to reissue it.", "bill_expired")
    if bill.status != Bill.Status.PRICED:
        raise DomainError("Bill must be priced before payment." if bill.status == Bill.Status.OPEN else "Bill is not payable.", "bill_not_payable")
    if bill.customer_id != customer.id:
        raise DomainError("This bill belongs to another customer.", "bill_claimed")
    if bill.payments.filter(status__in=[T.SUCCESSFUL, T.PARTIALLY_REFUNDED, T.REFUNDED]).exists():
        raise DomainError("This bill has already been paid.", "already_paid")
    in_flight = bill.payments.filter(status__in=[T.INITIATED, T.PENDING]).first()
    if in_flight:
        return in_flight  # one live payment per bill

    provider = bill.branch.city.payment_provider  # per-city data, not code
    get_gateway(provider)  # fail early if the provider is not configured
    try:
        return PaymentTransaction.objects.create(
            bill=bill, customer=customer, provider=provider, provider_reference=f"init_{uuid.uuid4().hex}",
            idempotency_key=idempotency_key, amount=bill.total_payable, currency=bill.currency, status=T.INITIATED,
        )
    except IntegrityError:
        raise DomainError("Duplicate payment request.", "duplicate_payment") from None


def _ensure_checkout(payment: PaymentTransaction, customer) -> PaymentTransaction:
    """Start (or resume) provider checkout for an attempt that has none yet. Network call happens outside any DB lock."""
    if payment.status != T.INITIATED:
        return payment
    gateway = get_gateway(payment.provider)
    bill = Bill.objects.select_related("branch__restaurant").get(pk=payment.bill_id)
    checkout = gateway.create_checkout(
        amount=payment.amount, currency=payment.currency, bill=bill, restaurant_name=bill.branch.restaurant.name,
        idempotency_key=payment.idempotency_key, customer=customer, payment_id=payment.pk,
    )
    with transaction.atomic():
        payment = PaymentTransaction.objects.select_for_update().get(pk=payment.pk)
        if payment.status == T.INITIATED:
            payment.provider_reference = checkout["reference"]
            payment.checkout_url = checkout.get("url", "")
            payment.checkout_data = checkout.get("data", {})
            payment.status = T.PENDING
            payment.save(update_fields=["provider_reference", "checkout_url", "checkout_data", "status", "updated_at"])
    return payment


def process_webhook(provider: str, raw_body: bytes, signature: str, headers=None) -> dict:
    """Public entry point. A verified event whose amount/currency does not match is recorded for review even though
    the request itself is rejected (the inner transaction rolls back, so the evidence is written here)."""
    try:
        return _process_webhook(provider, raw_body, signature, headers)
    except DomainError as exc:
        if exc.code == "amount_mismatch":
            try:
                ev = get_gateway(provider).parse_event(raw_body, headers) or {}
                PaymentWebhookEvent.objects.get_or_create(
                    provider=provider, event_id=ev.get("event_id", "unknown"),
                    defaults={"event_type": str(ev.get("type", ""))[:64], "payload": json.loads(raw_body), "processed": True, "outcome": "REJECTED: amount or currency mismatch"})
            except Exception:  # noqa: BLE001 - recording evidence must never mask the original rejection
                pass
        raise


def _process_webhook(provider: str, raw_body: bytes, signature: str, headers=None) -> dict:
    """The only path that can confirm a payment or finish a refund. Signature checked over the raw body, events
    deduplicated, amount and currency verified. Provider-specific formats are normalised by the gateway."""
    gateway = get_gateway(provider)
    if not gateway.verify_signature(raw_body, signature):
        raise DomainError("Invalid webhook signature.", "bad_signature")
    try:
        ev = gateway.parse_event(raw_body, headers)
        raw = json.loads(raw_body)
    except (ValueError, KeyError, TypeError):
        raise DomainError("Malformed webhook payload.", "bad_payload") from None
    if ev is None:
        return {"status": "ignored"}
    event_id, event_type = ev["event_id"], ev["type"]

    with transaction.atomic():
        event, created = PaymentWebhookEvent.objects.get_or_create(
            provider=provider, event_id=event_id, defaults={"event_type": event_type[:64], "payload": raw}
        )
        if not created and event.processed:
            return {"status": "duplicate", "event_id": event_id}

        if event_type.startswith("refund."):
            outcome = _apply_refund_event(provider, ev, event)
            event.processed, event.outcome = True, outcome
            event.save()
            return {"status": outcome, "event_id": event_id}

        payment = PaymentTransaction.objects.select_for_update(of=("self",)).select_related("bill__branch__restaurant").filter(
            provider=provider, provider_reference=ev.get("reference")
        ).first()
        if payment is None:
            event.processed, event.outcome = True, "unknown payment reference"
            event.save()
            raise DomainError("Unknown payment reference.", "unknown_payment")

        try:
            outcome = _settle_payment(payment, ev, event_id)
        except DomainError:
            event.processed, event.outcome = True, "amount or currency mismatch"
            event.save()
            raise
        event.processed, event.outcome = True, outcome
        event.save()
    return {"status": outcome, "event_id": event_id}


def _settle_payment(payment, ev, event_id) -> str:
    """Apply a verified provider outcome (from a webhook OR a direct status check) to a locked payment row."""
    kind = ev["type"]
    if kind == "payment.succeeded":
        if q(D(ev.get("amount") or "-1")) != payment.amount or (ev.get("currency") or "").upper() != payment.currency:
            AuditLog.record(None, "payment.mismatch", payment, {"event": event_id})
            raise DomainError("Webhook amount does not match the payment.", "amount_mismatch")
        if payment.status in (T.PENDING, T.INITIATED, T.FAILED):  # FAILED -> SUCCESSFUL covers a late capture after we gave up
            payment.status, payment.completed_at = T.SUCCESSFUL, timezone.now()
            payment.provider_payment_id = ev.get("payment_ref") or payment.provider_payment_id
            payment.failure_reason = ""
            payment.save(update_fields=["status", "completed_at", "provider_payment_id", "failure_reason", "updated_at"])
            bill = payment.bill
            bill.status, bill.paid_at = Bill.Status.PAID, payment.completed_at
            bill.save(update_fields=["status", "paid_at", "updated_at"])
            for bd in bill.discounts.exclude(rule__isnull=True):
                DiscountUsage.objects.get_or_create(rule_id=bd.rule_id, bill=bill, defaults={"customer": bill.customer, "amount": bd.amount})
            record_payment_settlement(payment)
            _notify_paid(payment, bill)
        return "succeeded"
    if kind == "payment.failed":
        if payment.status in (T.PENDING, T.INITIATED):  # a late "failed" can never undo a success
            payment.status = T.FAILED
            payment.failure_reason = str(ev.get("reason", ""))[:255]
            payment.save(update_fields=["status", "failure_reason", "updated_at"])
        return "failed"
    return "ignored"


STALE_CHECKOUT = timedelta(minutes=30)      # an attempt that never got a provider checkout
POLL_AFTER = timedelta(seconds=20)          # webhook is considered late after this
GIVE_UP_AFTER = timedelta(hours=24)         # provider sessions expire by then


@transaction.atomic
def refresh_payment(payment: PaymentTransaction, force=False) -> PaymentTransaction:
    """Self-heal a payment whose webhook is late or lost by asking the provider directly. Idempotent and safe to repeat:
    it applies the same checks (amount, currency) and the same single code path as a webhook."""
    payment = PaymentTransaction.objects.select_for_update(of=("self",)).select_related("bill__branch__restaurant").get(pk=payment.pk)
    if payment.status not in (T.PENDING, T.INITIATED):
        return payment
    age = timezone.now() - payment.created_at
    if payment.status == T.INITIATED:
        if age > STALE_CHECKOUT:  # checkout never started (provider was down); free the bill for a fresh try
            payment.status, payment.failure_reason = T.FAILED, "Checkout could not be started"
            payment.save(update_fields=["status", "failure_reason", "updated_at"])
        return payment
    if not force and age < POLL_AFTER:
        return payment
    try:
        ev = get_gateway(payment.provider).fetch_status(payment)
    except DomainError:
        ev = None  # provider not configured right now; leave the payment as is
    if ev:
        event, created = PaymentWebhookEvent.objects.get_or_create(
            provider=payment.provider, event_id=ev["event_id"], defaults={"event_type": ev["type"][:64], "payload": {"source": "poll"}})
        if created or not event.processed:
            outcome = _settle_payment(payment, ev, ev["event_id"])
            event.processed, event.outcome = True, f"poll: {outcome}"
            event.save()
    elif age > GIVE_UP_AFTER:
        payment.status, payment.failure_reason = T.FAILED, "Payment was not completed in time"
        payment.save(update_fields=["status", "failure_reason", "updated_at"])
    payment.refresh_from_db()
    return payment


def reconcile_pending(limit=200) -> dict:
    """Batch job for a scheduler: checks every open payment past its grace period. Safe to run as often as you like."""
    cutoff = timezone.now() - POLL_AFTER
    ids = list(PaymentTransaction.objects.filter(status__in=[T.PENDING, T.INITIATED], created_at__lt=cutoff)
               .order_by("created_at").values_list("pk", flat=True)[:limit])
    out = {"checked": len(ids), "succeeded": 0, "failed": 0}
    for pk in ids:
        before = PaymentTransaction.objects.get(pk=pk)
        after = refresh_payment(before)
        if after.status == T.SUCCESSFUL:
            out["succeeded"] += 1
        elif after.status == T.FAILED:
            out["failed"] += 1
    return out


def _apply_refund_event(provider, ev, event) -> str:
    """A provider confirmed (or rejected) a refund. Only now do totals and the settlement ledger change."""
    payment = PaymentTransaction.objects.select_for_update(of=("self",)).select_related("bill__customer").filter(
        provider=provider, provider_payment_id=ev.get("payment_ref") or "-").first()
    if payment is None:
        return "unknown payment"
    refund = payment.refunds.select_for_update().filter(provider_reference=ev.get("refund_ref") or "-").first()
    if refund is None:
        return "unknown refund"  # e.g. made in the provider dashboard; reconcile manually
    if refund.status != PaymentRefund.Status.PENDING:
        return "already final"
    if q(D(ev.get("amount") or "-1")) != refund.amount or (ev.get("currency") or "").upper() != refund.currency:
        AuditLog.record(None, "refund.mismatch", payment, {"refund_id": refund.id})
        return "amount or currency mismatch"
    if ev["type"] == "refund.succeeded":
        _finalise_refund(refund, payment, refund.approved_by)
        return "refund succeeded"
    refund.status, refund.decided_at = PaymentRefund.Status.FAILED, timezone.now()
    refund.save(update_fields=["status", "decided_at", "updated_at"])
    AuditLog.record(None, "payment.refund_failed", payment, {"refund_id": refund.id})
    return "refund failed"


def _needs_second_approval(amount) -> bool:
    threshold = Decimal(str(settings.FODEE_REFUND_APPROVAL_THRESHOLD or "0"))
    return threshold > 0 and q(amount) >= threshold


RESERVING = [PaymentRefund.Status.PENDING, PaymentRefund.Status.AWAITING_APPROVAL]


def _validate_refund(payment, amount, exclude_id=None):
    if payment.status not in (T.SUCCESSFUL, T.PARTIALLY_REFUNDED):
        raise DomainError("Only successful payments can be refunded.", "not_refundable")
    if amount <= 0:
        raise DomainError("Refund amount must be positive.", "bad_amount")
    held = payment.refunds.filter(status__in=RESERVING)
    if exclude_id:
        held = held.exclude(pk=exclude_id)
    reserved = sum((r.amount for r in held), Decimal("0"))  # pending and awaiting-approval refunds reserve the balance
    if amount > q(payment.amount - payment.refunded_amount - reserved):
        raise DomainError("Refund exceeds the remaining refundable amount.", "refund_too_large")


def _finalise_refund(refund, payment, approver=None):
    """Money has really been refunded: update totals and write the settlement ledger line."""
    refund.status, refund.approved_by, refund.decided_at = PaymentRefund.Status.SUCCEEDED, approver, timezone.now()
    refund.save(update_fields=["status", "approved_by", "decided_at", "updated_at"])
    payment.refunded_amount = q(payment.refunded_amount + refund.amount)
    payment.status = T.REFUNDED if payment.refunded_amount >= payment.amount else T.PARTIALLY_REFUNDED
    payment.save(update_fields=["refunded_amount", "status", "updated_at"])
    record_refund_adjustment(refund)
    notify(payment.bill.customer, "Refund issued", f"{money(refund.amount, payment.currency)} was refunded for bill {payment.bill.bill_number}.")
    AuditLog.record(approver or refund.requested_by, "payment.refund", payment, {"amount": str(refund.amount), "reason": refund.reason, "refund_id": refund.id})


def _execute_refund(refund, payment, approver=None):
    """Ask the provider to refund. Instant results are finalised now; slow ones stay PENDING until the signed webhook."""
    gateway = get_gateway(payment.provider)
    key = refund.idempotency_key or f"refund-{refund.pk}"
    reference, state = gateway.refund(payment, refund.amount, key)
    refund.provider_reference, refund.approved_by = reference, approver
    refund.status = PaymentRefund.Status.PENDING
    refund.save(update_fields=["provider_reference", "approved_by", "status", "updated_at"])
    if state == "succeeded":
        _finalise_refund(refund, payment, approver)
    else:
        AuditLog.record(approver or refund.requested_by, "payment.refund_pending", payment, {"refund_id": refund.id})


@transaction.atomic
def create_refund(payment: PaymentTransaction, amount, reason="", requested_by=None, idempotency_key=None) -> PaymentRefund:
    """Refund now, or park it for a second person when it is at or above the approval threshold (maker-checker).
    With an idempotency key, replaying the same request returns the same refund and never refunds twice."""
    payment = PaymentTransaction.objects.select_for_update(of=("self",)).select_related("bill__customer").get(pk=payment.pk)
    amount = q(amount)
    if idempotency_key:
        existing = PaymentRefund.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            if existing.payment_id != payment.id or existing.amount != amount:
                raise DomainError("Idempotency key was already used for a different refund.", "idempotency_conflict")
            return existing
    _validate_refund(payment, amount)
    refund = PaymentRefund.objects.create(
        payment=payment, amount=amount, currency=payment.currency, reason=(reason or "")[:255],
        status=PaymentRefund.Status.AWAITING_APPROVAL, requested_by=requested_by, idempotency_key=idempotency_key or None,
    )
    if _needs_second_approval(amount):
        AuditLog.record(requested_by, "payment.refund_requested", payment, {"amount": str(amount), "refund_id": refund.id})
        return refund
    _execute_refund(refund, payment, approver=requested_by)
    return refund


@transaction.atomic
def decide_refund(refund: PaymentRefund, approver, approve: bool, note="") -> PaymentRefund:
    refund = PaymentRefund.objects.select_for_update(of=("self",)).select_related("payment").get(pk=refund.pk)
    if refund.status != PaymentRefund.Status.AWAITING_APPROVAL:
        raise DomainError("This refund is not waiting for approval.", "not_pending")
    if refund.requested_by_id == approver.id:
        raise DomainError("A different person must approve this refund.", "same_person")
    payment = PaymentTransaction.objects.select_for_update(of=("self",)).select_related("bill__customer").get(pk=refund.payment_id)
    if not approve:
        refund.status, refund.approved_by, refund.decided_at, refund.decision_note = PaymentRefund.Status.REJECTED, approver, timezone.now(), (note or "")[:255]
        refund.save(update_fields=["status", "approved_by", "decided_at", "decision_note", "updated_at"])
        AuditLog.record(approver, "payment.refund_rejected", payment, {"refund_id": refund.id})
        return refund
    _validate_refund(payment, refund.amount, exclude_id=refund.id)  # still refundable? (its own reservation excluded)
    refund.decision_note = (note or "")[:255]
    _execute_refund(refund, payment, approver=approver)
    return refund


@transaction.atomic
def open_dispute(payment: PaymentTransaction, reason, opened_by=None, amount=None, provider_reference="") -> Dispute:
    payment = PaymentTransaction.objects.select_for_update().get(pk=payment.pk)
    if payment.status not in (T.SUCCESSFUL, T.PARTIALLY_REFUNDED):
        raise DomainError("Only captured payments can be disputed.", "not_disputable")
    if not str(reason or "").strip():
        raise DomainError("A reason is required.", "reason_required")
    amount = q(amount) if amount else q(payment.amount - payment.refunded_amount)
    if amount <= 0 or amount > q(payment.amount - payment.refunded_amount):
        raise DomainError("Dispute amount is not valid for this payment.", "bad_amount")
    dispute = Dispute.objects.create(
        payment=payment, amount=amount, currency=payment.currency, reason=str(reason)[:255], opened_by=opened_by,
        provider_reference=provider_reference, previous_payment_status=payment.status, evidence_due_at=timezone.now() + timedelta(days=7),
    )
    payment.status = T.DISPUTED
    payment.save(update_fields=["status", "updated_at"])
    AuditLog.record(opened_by, "dispute.opened", payment, {"dispute_id": dispute.id, "amount": str(amount)})
    return dispute


@transaction.atomic
def submit_dispute_evidence(dispute: Dispute, notes, by=None) -> Dispute:
    dispute = Dispute.objects.select_for_update().get(pk=dispute.pk)
    if dispute.status not in (Dispute.Status.OPEN, Dispute.Status.EVIDENCE_SUBMITTED):
        raise DomainError("This dispute is already closed.", "dispute_closed")
    if not str(notes or "").strip():
        raise DomainError("Evidence notes are required.", "evidence_required")
    dispute.evidence_notes, dispute.status = str(notes)[:5000], Dispute.Status.EVIDENCE_SUBMITTED
    dispute.save(update_fields=["evidence_notes", "status", "updated_at"])
    AuditLog.record(by, "dispute.evidence", dispute.payment, {"dispute_id": dispute.id})
    return dispute


@transaction.atomic
def resolve_dispute(dispute: Dispute, won: bool, by=None) -> Dispute:
    """Won: the payment returns to its earlier state. Lost: the amount is charged back through the ledger like a refund."""
    dispute = Dispute.objects.select_for_update(of=("self",)).select_related("payment__bill__customer").get(pk=dispute.pk)
    if dispute.status in (Dispute.Status.WON, Dispute.Status.LOST):
        raise DomainError("This dispute is already closed.", "dispute_closed")
    payment = PaymentTransaction.objects.select_for_update().get(pk=dispute.payment_id)
    dispute.resolved_at = timezone.now()
    if won:
        dispute.status = Dispute.Status.WON
        payment.status = dispute.previous_payment_status or T.SUCCESSFUL
        payment.save(update_fields=["status", "updated_at"])
    else:
        dispute.status = Dispute.Status.LOST
        refund = PaymentRefund.objects.create(
            payment=payment, amount=dispute.amount, currency=payment.currency, reason=f"Chargeback (dispute {dispute.id})",
            status=PaymentRefund.Status.SUCCEEDED, requested_by=by, approved_by=by, decided_at=timezone.now(),
            provider_reference=f"DISPUTE-{dispute.id}",
        )
        payment.refunded_amount = q(payment.refunded_amount + dispute.amount)
        payment.status = T.REFUNDED if payment.refunded_amount >= payment.amount else T.PARTIALLY_REFUNDED
        payment.save(update_fields=["refunded_amount", "status", "updated_at"])
        record_refund_adjustment(refund)
    dispute.save(update_fields=["status", "resolved_at", "updated_at"])
    notify(payment.bill.customer, "Dispute closed", f"The dispute on bill {payment.bill.bill_number} was closed.")
    AuditLog.record(by, "dispute.resolved", payment, {"dispute_id": dispute.id, "outcome": dispute.status})
    return dispute


def _notify_paid(payment, bill) -> None:
    restaurant = bill.branch.restaurant
    saved = money(bill.discount_total, payment.currency)
    notify(bill.customer, "Payment confirmed",
           f"You paid {money(payment.amount, payment.currency)} at {restaurant.name} (bill {bill.bill_number}) and saved {saved}.")
    notify(restaurant.owner, "New paid bill",
           f"Bill {bill.bill_number} was paid: {money(payment.amount, payment.currency)} at {bill.branch.name}.")
