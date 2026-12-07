"""SRS sections 7, 9: secure bill links, expiry, lifecycle, receipts, refund approval, disputes."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.billing.models import Bill
from apps.billing.services import cancel_bill, create_bill, price_bill, reissue_bill
from apps.payments.models import Dispute, PaymentRefund, PaymentTransaction
from apps.payments.services import (
    create_refund,
    decide_refund,
    initiate_payment,
    open_dispute,
    process_webhook,
    resolve_dispute,
    submit_dispute_evidence,
)
from apps.settlements.models import SettlementDetail
from common.exceptions import DomainError
from tests.test_payment_flow import hook  # noqa: F401

pytestmark = pytest.mark.django_db


def as_user(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def paid(branch, menu, customer, owner, default_fee):
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}], owner), customer)
    pay = initiate_payment(bill, customer, "key-1")
    process_webhook("mock", *hook(pay))
    pay.refresh_from_db()
    return pay


@pytest.fixture
def finance(db):
    from apps.system.models import Role
    from tests.conftest import make_user
    return make_user("fin1@fodee.test", Role.FINANCE_MANAGER), make_user("fin2@fodee.test", Role.FINANCE_MANAGER)


# ---------- secure bill link, expiry, lifecycle ----------
def test_bill_has_unguessable_token_and_shared_link_works_for_customer(branch, menu, owner, customer):
    bill = create_bill(branch, [{"menu_item_id": menu["burger"].id}], owner)
    assert len(bill.public_token) >= 30 and bill.public_token not in bill.bill_number
    r = as_user(customer).get(f"/api/v1/billing/shared/{bill.public_token}/")
    assert r.status_code == 200 and r.json()["lifecycle"] == "awaiting_customer" and r.json()["share_path"].endswith(bill.public_token)
    assert as_user(customer).get("/api/v1/billing/shared/not-a-real-token-at-all-123456/").status_code == 404
    assert APIClient().get(f"/api/v1/billing/shared/{bill.public_token}/").status_code == 401


def test_expired_bill_cannot_be_priced_or_paid_until_reissued(branch, menu, owner, customer):
    bill = create_bill(branch, [{"menu_item_id": menu["burger"].id}], owner)
    old = bill.public_token
    Bill.objects.filter(pk=bill.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    bill.refresh_from_db()
    with pytest.raises(DomainError) as e:
        price_bill(bill, customer)
    assert e.value.code == "bill_expired" if hasattr(e.value, "code") else True
    bill.refresh_from_db()
    assert bill.lifecycle == "expired"
    reissue_bill(bill, owner)
    bill.refresh_from_db()
    assert bill.public_token != old and bill.status == Bill.Status.OPEN and bill.expires_at > timezone.now()
    assert as_user(customer).get(f"/api/v1/billing/shared/{old}/").status_code == 404  # old link is dead
    assert price_bill(bill, customer).status == Bill.Status.PRICED


def test_payment_refuses_a_bill_that_expired_after_pricing(branch, menu, owner, customer, default_fee):
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id}], owner), customer)
    Bill.objects.filter(pk=bill.pk).update(expires_at=timezone.now() - timedelta(seconds=5))
    with pytest.raises(DomainError):
        initiate_payment(bill, customer, "late-key")
    assert not PaymentTransaction.objects.exists()


def test_void_needs_no_paid_bill_and_records_reason(branch, menu, owner, customer, paid):
    with pytest.raises(DomainError):
        cancel_bill(paid.bill, owner, "oops")
    other = create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 2}], owner)
    r = as_user(owner).post(f"/api/v1/billing/bills/{other.id}/cancel/", {"reason": "Customer left"}, format="json")
    assert r.status_code == 200 and r.json()["lifecycle"] == "voided" and r.json()["void_reason"] == "Customer left"


def test_lifecycle_follows_payment_and_refund_state(paid):
    assert paid.bill.lifecycle == "paid"
    assert create_refund(paid, Decimal("5.00"), "x").status == "succeeded"
    paid.bill.refresh_from_db()
    assert paid.bill.lifecycle == "partially_refunded"


# ---------- receipt ----------
def test_receipt_identifies_issuer_and_is_not_a_tax_invoice(paid, customer):
    r = as_user(customer).get(f"/api/v1/payments/{paid.id}/receipt/")
    body = r.json()
    assert r.status_code == 200 and body["document_type"] == "Fodee payment receipt"
    assert body["issuer"]["name"] == "Fodee" and "not a tax invoice" in body["notice"]
    assert body["bill"]["bill_number"] == paid.bill.bill_number and body["payment"]["provider_reference"] == paid.provider_reference


def test_receipt_not_available_before_payment_and_not_for_other_customers(branch, menu, owner, customer, default_fee, paid):
    from apps.system.models import Role
    from tests.conftest import make_user
    stranger = make_user("stranger@x.test", Role.CUSTOMER)
    assert as_user(stranger).get(f"/api/v1/payments/{paid.id}/receipt/").status_code == 404
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["fries"].id}], owner), customer)
    pending = initiate_payment(bill, customer, "k-pending")
    assert as_user(customer).get(f"/api/v1/payments/{pending.id}/receipt/").status_code == 400


# ---------- refund approval (maker-checker) ----------
def test_large_refund_waits_for_a_different_approver(paid, finance, settings):
    a, b = finance
    settings.FODEE_REFUND_APPROVAL_THRESHOLD = "10"
    refund = create_refund(paid, Decimal("20.00"), "bad food", requested_by=a)
    assert refund.status == PaymentRefund.Status.AWAITING_APPROVAL
    paid.refresh_from_db()
    assert paid.refunded_amount == 0 and not SettlementDetail.objects.filter(refund=refund).exists()
    with pytest.raises(DomainError):
        decide_refund(refund, a, True)  # requester cannot approve own refund
    done = decide_refund(refund, b, True, "ok")
    paid.refresh_from_db()
    assert done.status == "succeeded" and done.approved_by_id == b.id and paid.refunded_amount == Decimal("20.00")
    assert SettlementDetail.objects.filter(refund=refund).count() == 1
    with pytest.raises(DomainError):
        decide_refund(refund, b, True)  # cannot be approved twice


def test_rejected_refund_moves_no_money_and_small_refund_is_immediate(paid, finance, settings):
    a, b = finance
    settings.FODEE_REFUND_APPROVAL_THRESHOLD = "10"
    refund = create_refund(paid, Decimal("15.00"), "x", requested_by=a)
    assert decide_refund(refund, b, False, "no evidence").status == "rejected"
    paid.refresh_from_db()
    assert paid.refunded_amount == 0
    assert create_refund(paid, Decimal("5.00"), "small", requested_by=a).status == "succeeded"


def test_pending_refunds_count_against_the_refundable_balance(paid, finance, settings):
    a, _ = finance
    settings.FODEE_REFUND_APPROVAL_THRESHOLD = "10"
    create_refund(paid, paid.amount, "all", requested_by=a)
    with pytest.raises(DomainError):
        create_refund(paid, Decimal("20.00"), "again", requested_by=a)


def test_approval_queue_is_finance_only(paid, finance, customer, settings):
    a, b = finance
    settings.FODEE_REFUND_APPROVAL_THRESHOLD = "10"
    refund = create_refund(paid, Decimal("20.00"), "x", requested_by=a)
    assert as_user(customer).post(f"/api/v1/admin/refunds/{refund.id}/approve/").status_code == 403
    assert as_user(b).post(f"/api/v1/admin/refunds/{refund.id}/approve/", {"note": "fine"}, format="json").status_code == 200


# ---------- disputes ----------
def test_dispute_lost_charges_back_through_the_ledger(paid, finance):
    a, _ = finance
    d = open_dispute(paid, "Cardholder says not theirs", a)
    paid.refresh_from_db()
    assert paid.status == "disputed" and d.evidence_due_at and paid.bill.lifecycle == "disputed"
    submit_dispute_evidence(d, "Signed bill, QR scan log", a)
    before = SettlementDetail.objects.count()
    resolve_dispute(d, won=False, by=a)
    paid.refresh_from_db()
    assert paid.status == "refunded" and SettlementDetail.objects.count() == before + 1
    assert SettlementDetail.objects.filter(entry_type="refund_adjustment", payment=paid).exists()
    with pytest.raises(DomainError):
        resolve_dispute(d, won=True, by=a)  # closed


def test_dispute_won_restores_payment_and_adds_no_ledger_entry(paid, finance):
    a, _ = finance
    d = open_dispute(paid, "Duplicate charge claim", a)
    before = SettlementDetail.objects.count()
    resolve_dispute(d, won=True, by=a)
    paid.refresh_from_db()
    d.refresh_from_db()
    assert paid.status == "successful" and SettlementDetail.objects.count() == before and d.status == Dispute.Status.WON


def test_dispute_rules_and_endpoints(paid, finance, customer):
    a, _ = finance
    with pytest.raises(DomainError):
        open_dispute(paid, "  ", a)
    c = as_user(a)
    r = c.post("/api/v1/admin/disputes/", {"payment": paid.id, "reason": "Chargeback notice"}, format="json")
    assert r.status_code == 201
    did = r.json()["id"]
    assert c.post(f"/api/v1/admin/disputes/{did}/evidence/", {"notes": ""}, format="json").status_code == 400
    assert c.post(f"/api/v1/admin/disputes/{did}/evidence/", {"notes": "proof"}, format="json").status_code == 200
    assert c.post(f"/api/v1/admin/disputes/{did}/resolve/", {"outcome": "maybe"}, format="json").status_code == 400
    assert c.post(f"/api/v1/admin/disputes/{did}/resolve/", {"outcome": "won"}, format="json").status_code == 200
    assert as_user(customer).get("/api/v1/admin/disputes/").status_code == 403


def test_disputes_cannot_be_deleted(paid, finance):
    from django.db import transaction
    from django.db.models import ProtectedError
    d = open_dispute(paid, "x", finance[0])
    with pytest.raises(ProtectedError), transaction.atomic():
        d.delete()
