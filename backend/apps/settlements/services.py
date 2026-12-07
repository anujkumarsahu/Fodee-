
from django.conf import settings
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.system.models import AuditLog
from common.exceptions import DomainError
from common.money import ZERO, D, percent_of, q

from .models import ServiceChargeRule, SettlementBatch, SettlementDetail


def get_active_rule(restaurant, currency, when=None):
    """Restaurant-specific rule wins over the global rule; latest effective rule wins within a scope."""
    when = when or timezone.now()
    base = ServiceChargeRule.objects.filter(is_active=True, effective_from__lte=when).filter(
        Q(currency="") | Q(currency=currency)
    )
    return base.filter(restaurant=restaurant).first() or base.filter(restaurant__isnull=True).first()


def _basis_amount(bill, basis):
    return {
        ServiceChargeRule.Basis.ORIGINAL_SUBTOTAL: bill.subtotal,
        ServiceChargeRule.Basis.DISCOUNTED_SUBTOTAL: bill.discounted_subtotal,
        ServiceChargeRule.Basis.TOTAL_PAYABLE: bill.total_payable,
    }[basis]


def calculate_fee(bill, restaurant, when=None):
    rule = get_active_rule(restaurant, bill.currency, when)
    if rule:
        percentage, fixed, basis, rule_id = rule.percentage, rule.fixed_amount, rule.basis, rule.id
    else:
        percentage = D(settings.FODEE_DEFAULT_SERVICE_CHARGE_PERCENT)
        fixed = ZERO
        basis = settings.FODEE_DEFAULT_SERVICE_CHARGE_BASIS
        rule_id = None
    basis_amount = q(_basis_amount(bill, basis))
    fee = q(percent_of(basis_amount, percentage) + q(fixed))
    fee = min(fee, q(bill.total_payable))  # Fodee never charges more than the customer paid
    snapshot = {
        "rule_id": rule_id, "percentage": str(percentage), "fixed_amount": str(fixed),
        "basis": str(basis), "basis_amount": str(basis_amount), "fee": str(fee),
    }
    return fee, snapshot


def record_payment_settlement(payment) -> SettlementDetail:
    """Called once, inside the payment-success transaction. Fee is frozen at this moment."""
    bill = payment.bill
    restaurant = bill.branch.restaurant
    fee, snapshot = calculate_fee(bill, restaurant)
    detail, _ = SettlementDetail.objects.get_or_create(
        payment=payment, entry_type=SettlementDetail.EntryType.PAYMENT,
        defaults=dict(
            restaurant=restaurant, branch=bill.branch, currency=payment.currency, gross_amount=payment.amount,
            fodee_fee=fee, restaurant_payable=q(payment.amount - fee), fee_snapshot=snapshot,
        ),
    )
    if settings.FODEE_PAYOUT_MODE == "instant":
        _instant_payout(detail)
    return detail


def _instant_payout(detail) -> None:
    """Split at payment time: fee is already frozen on the line; the restaurant's share goes out as its own payout."""
    if detail.batch_id or detail.restaurant_payable <= ZERO:
        return
    batch = SettlementBatch.objects.create(
        restaurant=detail.restaurant, currency=detail.currency, total_payable=detail.restaurant_payable,
        status=SettlementBatch.Status.PROCESSING, payout_reference=f"AUTO-{detail.payment_id}",
    )
    SettlementDetail.objects.filter(pk=detail.pk).update(batch=batch)
    detail.batch = batch
    AuditLog.record(None, "settlement.instant_payout", batch, {"payment": detail.payment_id, "payable": str(detail.restaurant_payable), "fee": str(detail.fodee_fee)})


def record_refund_adjustment(refund) -> SettlementDetail:
    payment = refund.payment
    original = SettlementDetail.objects.get(payment=payment, entry_type=SettlementDetail.EntryType.PAYMENT)
    ratio = D(refund.amount) / D(payment.amount)
    fee_back = q(original.fodee_fee * ratio)
    restaurant_share = q(D(refund.amount) - fee_back)
    return SettlementDetail.objects.create(
        restaurant=original.restaurant, branch=original.branch, payment=payment, refund=refund,
        entry_type=SettlementDetail.EntryType.REFUND_ADJUSTMENT, currency=payment.currency,
        gross_amount=-q(refund.amount), fodee_fee=-fee_back, restaurant_payable=-restaurant_share,
        fee_snapshot={"refund_id": refund.id, "ratio": str(ratio), "original_fee": str(original.fodee_fee)},
    )


@transaction.atomic
def create_batch(restaurant, actor=None) -> SettlementBatch:
    """Group all unbatched settlement lines of a restaurant into one payout batch."""
    details = list(
        SettlementDetail.objects.select_for_update().filter(restaurant=restaurant, batch__isnull=True)
    )
    if not details:
        raise DomainError("Nothing to settle for this restaurant.", "nothing_to_settle")
    currencies = {d.currency for d in details}
    if len(currencies) > 1:
        raise DomainError("Cannot mix currencies in one settlement batch.", "mixed_currency")
    total = q(sum((d.restaurant_payable for d in details), ZERO))
    if total <= 0:
        # Refund adjustments exceed new sales. Leave the lines unbatched so they carry forward into a later payout.
        raise DomainError("The payout for this restaurant is not positive; adjustments carry forward to the next batch.", "non_positive_payout")
    batch = SettlementBatch.objects.create(
        restaurant=restaurant, currency=currencies.pop(), total_payable=total, status=SettlementBatch.Status.PENDING
    )
    SettlementDetail.objects.filter(pk__in=[d.pk for d in details]).update(batch=batch)
    AuditLog.record(actor, "settlement.batch_created", batch, {"total": str(total), "lines": len(details)})
    return batch


VALID_TRANSITIONS = {
    "pending": {"processing", "on_hold"},
    "processing": {"completed", "failed", "on_hold"},
    "on_hold": {"processing"},
    "failed": {"processing"},
    "completed": {"reconciled"},
    "reconciled": set(),
}


@transaction.atomic
def set_batch_status(batch, new_status, actor=None, payout_reference="", failure_reason=""):
    if new_status not in VALID_TRANSITIONS.get(batch.status, set()):
        raise DomainError(f"Cannot move a {batch.status} batch to {new_status}.", "bad_transition")
    old = batch.status
    batch.status = new_status
    if payout_reference:
        batch.payout_reference = payout_reference
    if new_status == "failed":
        batch.failure_reason = failure_reason
    batch.save()
    AuditLog.record(actor, "settlement.status_changed", batch, {"from": old, "to": new_status})
    return batch


def restaurant_totals(restaurant_ids=None):
    qs = SettlementDetail.objects.all()
    if restaurant_ids is not None:
        qs = qs.filter(restaurant_id__in=restaurant_ids)
    agg = qs.aggregate(gross=Sum("gross_amount"), fee=Sum("fodee_fee"), payable=Sum("restaurant_payable"))
    return {k: str(q(v or 0)) for k, v in agg.items()}
