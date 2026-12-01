"""Centralised discount engine. The ONLY place discounts are calculated.

Rules are evaluated in the branch city's local time (stored UTC, presented local).
Historical bills keep the snapshot written at pricing time and are never recalculated.
"""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from apps.customers.models import is_verified_student
from common.money import ZERO, percent_of, q

from .models import DiscountRule, DiscountUsage


@dataclass
class AppliedDiscount:
    rule_id: int
    rule_name: str
    kind: str
    value_type: str
    value: Decimal
    amount: Decimal
    sequence: int
    base_amount: Decimal


@dataclass
class DiscountResult:
    original_subtotal: Decimal
    discount_total: Decimal
    discounted_subtotal: Decimal
    policy: str
    local_time: str
    applied: list = field(default_factory=list)

    def snapshot(self):
        return {
            "original_subtotal": str(self.original_subtotal),
            "discount_total": str(self.discount_total),
            "discounted_subtotal": str(self.discounted_subtotal),
            "policy": self.policy,
            "local_time": self.local_time,
            "applied": [
                {
                    "rule_id": a.rule_id,
                    "rule_name": a.rule_name,
                    "kind": a.kind,
                    "value_type": a.value_type,
                    "value": str(a.value),
                    "amount": str(a.amount),
                    "sequence": a.sequence,
                    "base_amount": str(a.base_amount),
                }
                for a in self.applied
            ],
        }


def local_now(branch, when=None) -> datetime:
    when = when or timezone.now()
    return when.astimezone(ZoneInfo(branch.city.timezone))


def is_rule_eligible(rule: DiscountRule, branch, subtotal: Decimal, customer, when=None) -> bool:
    """Spec 11.1: every condition must hold."""
    local = local_now(branch, when)
    if rule.branch_id != branch.id or not rule.is_active or rule.is_suspended:
        return False
    if not branch.is_public:
        return False
    if rule.start_date and local.date() < rule.start_date:
        return False
    if rule.end_date and local.date() > rule.end_date:
        return False
    if rule.days_of_week and local.weekday() not in rule.days_of_week:
        return False
    if rule.start_time and rule.end_time:
        t = local.time().replace(tzinfo=None)
        if rule.start_time <= rule.end_time:
            if not (rule.start_time <= t < rule.end_time):
                return False
        else:  # window crossing midnight, e.g. 22:00-02:00
            if not (t >= rule.start_time or t < rule.end_time):
                return False
    if subtotal < rule.min_bill_amount:
        return False
    if rule.student_only and not is_verified_student(customer, when):
        return False
    if rule.usage_limit is not None and rule.usages.count() >= rule.usage_limit:
        return False
    if rule.per_customer_limit is not None:
        if customer is None or not getattr(customer, "is_authenticated", False):
            return False
        if DiscountUsage.objects.filter(rule=rule, customer=customer).count() >= rule.per_customer_limit:
            return False
    return True


def _raw_amount(rule: DiscountRule, base: Decimal) -> Decimal:
    if rule.value_type == DiscountRule.ValueType.PERCENT:
        amount = percent_of(base, rule.value)
    else:
        amount = q(rule.value)
    if rule.max_discount_amount is not None:
        amount = min(amount, q(rule.max_discount_amount))
    return min(amount, base)  # a discount can never push the bill below zero


def calculate_discounts(branch, subtotal, customer=None, when=None) -> DiscountResult:
    subtotal = q(subtotal)
    policy = settings.FODEE_DISCOUNT_STACKING_POLICY
    local = local_now(branch, when)
    rules = [
        r
        for r in DiscountRule.objects.filter(branch=branch, is_active=True, is_suspended=False).order_by("priority", "id")
        if is_rule_eligible(r, branch, subtotal, customer, when)
    ]
    applied, remaining = [], subtotal

    if policy == "highest_only":
        best = None
        for r in rules:
            amt = _raw_amount(r, subtotal)
            if best is None or amt > best[1]:
                best = (r, amt)
        if best and best[1] > ZERO:
            r, amt = best
            applied.append(AppliedDiscount(r.id, r.name, r.kind, r.value_type, r.value, amt, 1, subtotal))
            remaining = subtotal - amt
    else:
        for r in rules:
            if applied and not r.stackable:
                continue  # a non-stackable rule only applies alone
            base = subtotal if policy == "additive" else remaining
            amt = min(_raw_amount(r, base), remaining)  # additive: % of original, but never below zero
            if amt <= ZERO:
                continue
            applied.append(AppliedDiscount(r.id, r.name, r.kind, r.value_type, r.value, amt, len(applied) + 1, base))
            remaining = q(remaining - amt)
            if not r.stackable:
                break

    total = q(sum((a.amount for a in applied), ZERO))
    return DiscountResult(
        original_subtotal=subtotal,
        discount_total=total,
        discounted_subtotal=q(subtotal - total),
        policy=policy,
        local_time=local.isoformat(),
        applied=applied,
    )


def currently_valid_offers(city=None, when=None):
    """Public offers page: rules that are active, approved and valid right now (local time)."""
    qs = DiscountRule.objects.filter(is_active=True, is_suspended=False).select_related("branch__city", "branch__restaurant")
    if city is not None:
        qs = qs.filter(branch__city=city)
    out = []
    for r in qs:
        b = r.branch
        if not b.is_public:
            continue
        local = local_now(b, when)
        if r.end_date and local.date() > r.end_date:
            continue
        out.append(r)
    return out
