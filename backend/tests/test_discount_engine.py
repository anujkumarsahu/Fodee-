from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from django.test import override_settings

from apps.discounts.models import DiscountUsage
from apps.discounts.services import calculate_discounts

# 2026-11-23 is a Monday. Phoenix is UTC-7 all year (no DST).
MON_6PM_PHX = datetime(2026, 11, 24, 1, 0, tzinfo=UTC)     # Mon 18:00 local
MON_730PM_PHX = datetime(2026, 11, 24, 2, 30, tzinfo=UTC)  # Mon 19:30 local
TUE_NOON_PHX = datetime(2026, 11, 24, 19, 0, tzinfo=UTC)   # Tue 12:00 local

pytestmark = pytest.mark.django_db


def test_spec_example_sequential_happy_hour_then_student(branch, student, make_rule):
    """Spec 11.3: $100, 20% happy hour, then 5% student on the remaining $80 => $76."""
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"), priority=1)
    make_rule(branch, name="Student", kind="student", value=Decimal("5"), student_only=True, priority=2)
    r = calculate_discounts(branch, Decimal("100"), student, MON_6PM_PHX)
    assert [a.amount for a in r.applied] == [Decimal("20.00"), Decimal("4.00")]
    assert r.discount_total == Decimal("24.00")
    assert r.discounted_subtotal == Decimal("76.00")
    assert r.applied[1].base_amount == Decimal("80.00")


def test_student_discount_requires_verification(branch, customer, make_rule):
    make_rule(branch, kind="student", value=Decimal("5"), student_only=True)
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).discount_total == Decimal("0.00")


def test_expired_student_verification_gives_no_discount(branch, student, make_rule):
    from datetime import timedelta

    # relative to the evaluation time, so the test does not depend on today's date
    student.student_verifications.update(expires_at=MON_6PM_PHX - timedelta(days=1))
    make_rule(branch, kind="student", value=Decimal("5"), student_only=True)
    assert calculate_discounts(branch, Decimal("100"), student, MON_6PM_PHX).discount_total == Decimal("0.00")


def test_happy_hour_window_uses_branch_local_time(branch, customer, make_rule):
    make_rule(branch, kind="happy_hour", value=Decimal("20"), start_time=time(17), end_time=time(19))
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).discount_total == Decimal("20.00")
    assert calculate_discounts(branch, Decimal("100"), customer, MON_730PM_PHX).discount_total == Decimal("0.00")


def test_window_crossing_midnight(branch, customer, make_rule):
    make_rule(branch, value=Decimal("10"), start_time=time(22), end_time=time(2))
    late = datetime(2026, 11, 24, 6, 0, tzinfo=UTC)   # 23:00 local
    early = datetime(2026, 11, 24, 8, 30, tzinfo=UTC)  # 01:30 local
    day = datetime(2026, 11, 24, 19, 0, tzinfo=UTC)    # 12:00 local
    assert calculate_discounts(branch, Decimal("100"), customer, late).discount_total == Decimal("10.00")
    assert calculate_discounts(branch, Decimal("100"), customer, early).discount_total == Decimal("10.00")
    assert calculate_discounts(branch, Decimal("100"), customer, day).discount_total == Decimal("0.00")


def test_weekday_and_date_validity(branch, customer, make_rule):
    make_rule(branch, days_of_week=[1], start_date=date(2026, 11, 1), end_date=date(2026, 11, 30))  # Tuesdays
    assert calculate_discounts(branch, Decimal("100"), customer, TUE_NOON_PHX).discount_total == Decimal("10.00")
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).discount_total == Decimal("0.00")
    after = datetime(2026, 12, 8, 19, 0, tzinfo=UTC)  # a Tuesday after end_date
    assert calculate_discounts(branch, Decimal("100"), customer, after).discount_total == Decimal("0.00")


def test_minimum_bill_and_maximum_discount_cap(branch, customer, make_rule):
    make_rule(branch, value=Decimal("50"), min_bill_amount=Decimal("40"), max_discount_amount=Decimal("15"))
    assert calculate_discounts(branch, Decimal("30"), customer, MON_6PM_PHX).discount_total == Decimal("0.00")
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).discount_total == Decimal("15.00")


def test_fixed_discount_never_exceeds_bill(branch, customer, make_rule):
    make_rule(branch, value_type="fixed", value=Decimal("25"))
    r = calculate_discounts(branch, Decimal("10"), customer, MON_6PM_PHX)
    assert r.discount_total == Decimal("10.00") and r.discounted_subtotal == Decimal("0.00")


def test_non_stackable_rule_applies_alone(branch, customer, make_rule):
    make_rule(branch, name="Big", value=Decimal("30"), stackable=False, priority=1)
    make_rule(branch, name="Small", value=Decimal("10"), priority=2)
    r = calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX)
    assert [a.rule_name for a in r.applied] == ["Big"]


def test_non_stackable_rule_after_a_stackable_is_skipped(branch, customer, make_rule):
    make_rule(branch, name="First", value=Decimal("10"), priority=1)
    make_rule(branch, name="Solo", value=Decimal("30"), stackable=False, priority=2)
    assert [a.rule_name for a in calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).applied] == ["First"]


@override_settings(FODEE_DISCOUNT_STACKING_POLICY="highest_only")
def test_highest_only_policy(branch, customer, make_rule):
    make_rule(branch, name="Ten", value=Decimal("10"))
    make_rule(branch, name="Twenty", value=Decimal("20"))
    r = calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX)
    assert [a.rule_name for a in r.applied] == ["Twenty"] and r.discount_total == Decimal("20.00")


@override_settings(FODEE_DISCOUNT_STACKING_POLICY="additive")
def test_additive_policy_uses_original_subtotal(branch, customer, make_rule):
    make_rule(branch, name="A", value=Decimal("20"), priority=1)
    make_rule(branch, name="B", value=Decimal("10"), priority=2)
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).discount_total == Decimal("30.00")


def test_suspended_and_inactive_rules_are_ignored(branch, customer, make_rule):
    make_rule(branch, name="S", is_suspended=True)
    make_rule(branch, name="I", is_active=False)
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).applied == []


def test_unapproved_restaurant_gets_no_discounts(branch, restaurant, customer, make_rule):
    make_rule(branch)
    restaurant.status = "suspended"
    restaurant.save()
    branch.refresh_from_db()
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).applied == []


def test_usage_limits(branch, customer, student, make_rule):
    from apps.billing.models import Bill

    r = make_rule(branch, usage_limit=1, per_customer_limit=1)
    bill = Bill.objects.create(branch=branch, currency="USD")
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).discount_total == Decimal("10.00")
    DiscountUsage.objects.create(rule=r, customer=customer, bill=bill, amount=Decimal("10"))
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).discount_total == Decimal("0.00")
    assert calculate_discounts(branch, Decimal("100"), student, MON_6PM_PHX).discount_total == Decimal("0.00")  # global limit hit


def test_other_branch_rules_do_not_leak(branch, restaurant, phoenix, customer, make_rule):
    from apps.restaurants.models import RestaurantBranch

    other = RestaurantBranch.objects.create(restaurant=restaurant, city=phoenix, name="Airport", address="2 Sky Rd")
    make_rule(other, value=Decimal("50"))
    assert calculate_discounts(branch, Decimal("100"), customer, MON_6PM_PHX).applied == []


def test_rounding_is_commercial_two_places(branch, customer, make_rule):
    make_rule(branch, value=Decimal("15"))
    r = calculate_discounts(branch, Decimal("33.33"), customer, MON_6PM_PHX)
    assert r.discount_total == Decimal("5.00")  # 4.9995 -> 5.00
    assert r.discounted_subtotal == Decimal("28.33")
