"""Stripe and Razorpay behaviour with the provider SDK calls mocked and webhooks signed by hand."""
import hashlib
import hmac
import json
import time
from decimal import Decimal

import pytest

from apps.billing.services import create_bill, price_bill
from apps.payments import gateways
from apps.payments.models import PaymentRefund, PaymentTransaction
from apps.payments.services import create_refund, initiate_payment, process_webhook
from apps.settlements.models import SettlementDetail
from apps.settlements.services import create_batch
from common.exceptions import DomainError

pytestmark = pytest.mark.django_db
STRIPE_SECRET, RZP_SECRET = "whsec_test", "rzp_whsec"


@pytest.fixture(autouse=True)
def keys(settings):
    settings.STRIPE_SECRET_KEY, settings.STRIPE_WEBHOOK_SECRET = "sk_test_x", STRIPE_SECRET
    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET, settings.RAZORPAY_WEBHOOK_SECRET = "rzp_test_id", "rzp_secret", RZP_SECRET
    settings.FRONTEND_URL = "https://fodee.test"


@pytest.fixture
def priced(branch, menu, customer, make_rule, default_fee):
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    bill = create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}, {"menu_item_id": menu["fries"].id, "quantity": 2}], branch.restaurant.owner)
    return price_bill(bill, customer)


def stripe_sig(body, secret=STRIPE_SECRET, ts=None):
    ts = ts or int(time.time())
    return f"t={ts},v1=" + hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def stripe_paid(payment, event_id="evt_s1", amount_minor=None, currency="usd"):
    body = json.dumps({"id": event_id, "type": "checkout.session.completed", "data": {"object": {
        "id": payment.provider_reference, "payment_status": "paid", "payment_intent": "pi_123",
        "amount_total": amount_minor if amount_minor is not None else int(payment.amount * 100), "currency": currency}}}).encode()
    return body, stripe_sig(body)


@pytest.fixture
def stripe_city(phoenix):
    phoenix.payment_provider = "stripe"
    phoenix.save()


@pytest.fixture
def stripe_session(monkeypatch):
    calls = []

    class FakeSession:
        @staticmethod
        def create(**kw):
            calls.append(kw)
            return {"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"}

    class FakeStripe:
        api_key = None
        checkout = type("c", (), {"Session": FakeSession})
        Refund = type("R", (), {"create": staticmethod(lambda **kw: {"id": "re_1", "status": "succeeded" if not FakeStripe.slow else "pending"})})
        slow = False

    monkeypatch.setattr(gateways.StripeGateway, "_client", lambda self: FakeStripe)
    FakeStripe.calls = calls
    return FakeStripe


def test_stripe_checkout_returns_hosted_url_and_is_confirmed_only_by_signed_webhook(priced, customer, stripe_city, stripe_session):
    p = initiate_payment(priced, customer, "k1")
    assert p.status == "pending" and p.checkout_url.startswith("https://checkout.stripe.com/")
    sent = stripe_session.calls[0]
    assert sent["line_items"][0]["price_data"]["unit_amount"] == 8800 and sent["success_url"].startswith("https://fodee.test/")
    assert sent["idempotency_key"] == "checkout-k1"
    body, sig = stripe_paid(p)
    with pytest.raises(DomainError):
        process_webhook("stripe", body, "t=1,v1=bad")
    with pytest.raises(DomainError):
        process_webhook("stripe", body, stripe_sig(body, ts=int(time.time()) - 3600))  # stale timestamp
    p.refresh_from_db()
    assert p.status == "pending"
    assert process_webhook("stripe", body, sig)["status"] == "succeeded"
    assert process_webhook("stripe", body, sig)["status"] == "duplicate"
    p.refresh_from_db()
    assert p.status == "successful" and p.provider_payment_id == "pi_123"
    assert SettlementDetail.objects.filter(payment=p).count() == 1


def test_wrong_amount_or_currency_never_confirms(priced, customer, stripe_city, stripe_session):
    p = initiate_payment(priced, customer, "k1")
    body, sig = stripe_paid(p, amount_minor=100)
    with pytest.raises(DomainError):
        process_webhook("stripe", body, sig)
    body, sig = stripe_paid(p, event_id="evt_2", currency="eur")
    with pytest.raises(DomainError):
        process_webhook("stripe", body, sig)
    p.refresh_from_db()
    assert p.status == "pending"


def test_checkout_failure_keeps_attempt_and_retry_reuses_it(priced, customer, stripe_city, monkeypatch):
    state = {"fail": True}

    def create(self, **kw):
        if state["fail"]:
            raise DomainError("down", "provider_error")
        return gateways.Checkout(reference="cs_ok", url="https://checkout.stripe.com/x")

    monkeypatch.setattr(gateways.StripeGateway, "create_checkout", create)
    with pytest.raises(DomainError):
        initiate_payment(priced, customer, "retry-1")
    attempt = PaymentTransaction.objects.get(idempotency_key="retry-1")
    assert attempt.status == "initiated"
    state["fail"] = False
    again = initiate_payment(priced, customer, "retry-1")
    assert again.pk == attempt.pk and again.status == "pending" and again.provider_reference == "cs_ok"
    assert PaymentTransaction.objects.count() == 1


def test_unconfigured_provider_is_refused(priced, customer, stripe_city, settings):
    settings.STRIPE_SECRET_KEY = ""
    with pytest.raises(DomainError):
        initiate_payment(priced, customer, "k1")


def test_pending_refund_reserves_balance_and_changes_totals_only_after_webhook(priced, customer, stripe_city, stripe_session, admin):
    p = initiate_payment(priced, customer, "k1")
    process_webhook("stripe", *stripe_paid(p))
    p.refresh_from_db()
    stripe_session.slow = True
    r = create_refund(p, Decimal("30"), "late", admin, "rk-1")
    assert r.status == "pending"
    p.refresh_from_db()
    assert p.refunded_amount == 0 and not SettlementDetail.objects.filter(refund=r).exists()
    with pytest.raises(DomainError):  # 30 is reserved, only 58 left
        create_refund(p, Decimal("58.01"), "x", admin, "rk-2")
    assert create_refund(p, Decimal("30"), "late", admin, "rk-1").pk == r.pk  # replay
    with pytest.raises(DomainError):
        create_refund(p, Decimal("31"), "late", admin, "rk-1")  # same key, different request
    body = json.dumps({"id": "evt_r1", "type": "refund.updated", "data": {"object": {
        "id": "re_1", "status": "succeeded", "payment_intent": "pi_123", "amount": 3000, "currency": "usd"}}}).encode()
    assert process_webhook("stripe", body, stripe_sig(body))["status"] == "refund succeeded"
    p.refresh_from_db()
    r.refresh_from_db()
    assert r.status == "succeeded" and p.refunded_amount == Decimal("30.00") and p.status == "partially_refunded"
    assert SettlementDetail.objects.filter(refund=r).count() == 1


def test_failed_refund_releases_the_reservation(priced, customer, stripe_city, stripe_session, admin):
    p = initiate_payment(priced, customer, "k1")
    process_webhook("stripe", *stripe_paid(p))
    stripe_session.slow = True
    r = create_refund(p, Decimal("88"), "all", admin, "rk-1")
    body = json.dumps({"id": "evt_r2", "type": "refund.updated", "data": {"object": {
        "id": "re_1", "status": "failed", "payment_intent": "pi_123", "amount": 8800, "currency": "usd"}}}).encode()
    process_webhook("stripe", body, stripe_sig(body))
    r.refresh_from_db()
    p.refresh_from_db()
    assert r.status == PaymentRefund.Status.FAILED and p.refunded_amount == 0
    create_refund(p, Decimal("88"), "retry", admin, "rk-2")  # balance is refundable again


# ------------------------------------------------------------------ Razorpay
@pytest.fixture
def rzp_city(ranchi, phoenix):
    ranchi.payment_provider, ranchi.is_active = "razorpay", True
    ranchi.save()
    return ranchi


def test_razorpay_checkout_exposes_only_public_data_and_webhook_confirms(branch, menu, customer, default_fee, rzp_city, monkeypatch):
    branch.city = rzp_city
    branch.save()
    bill = price_bill(create_bill(branch, [{"name": "Thali", "unit_price": "500", "quantity": 1}], branch.restaurant.owner), customer)
    assert bill.currency == "INR"

    class Orders:
        @staticmethod
        def create(data):
            assert data["amount"] == int(bill.total_payable * 100) and data["currency"] == "INR"
            return {"id": "order_1", "amount": data["amount"], "currency": "INR"}

    client = type("C", (), {"order": Orders})
    monkeypatch.setattr(gateways.RazorpayGateway, "_client", lambda self: client)
    p = initiate_payment(bill, customer, "k1")
    blob = json.dumps(p.checkout_data)
    assert "rzp_test_id" in blob and "rzp_secret" not in blob and RZP_SECRET not in blob
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": "pay_1", "order_id": "order_1", "amount": int(bill.total_payable * 100), "currency": "INR"}}}}).encode()
    sig = hmac.new(RZP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    with pytest.raises(DomainError):
        process_webhook("razorpay", body, "0" * 64, {"X-Razorpay-Event-Id": "e1"})
    assert process_webhook("razorpay", body, sig, {"X-Razorpay-Event-Id": "e1"})["status"] == "succeeded"
    assert process_webhook("razorpay", body, sig, {"X-Razorpay-Event-Id": "e1"})["status"] == "duplicate"
    p.refresh_from_db()
    assert p.status == "successful" and p.provider_payment_id == "pay_1"


def test_minor_unit_conversion_follows_currency_exponent():
    assert gateways.to_minor(Decimal("88.00"), "USD") == 8800
    assert gateways.to_minor(Decimal("500"), "JPY") == 500
    assert gateways.to_minor(Decimal("1.234"), "KWD") == 1234


def test_non_positive_settlement_batch_is_rejected_and_carries_forward(priced, customer, admin):
    from apps.payments.models import PaymentTransaction as PT
    p = PT.objects.create(bill=priced, customer=customer, provider="mock", provider_reference="m1", idempotency_key="m1",
                          amount=priced.total_payable, currency="USD", status="successful")
    SettlementDetail.objects.create(restaurant=priced.branch.restaurant, branch=priced.branch, payment=p, entry_type="payment",
                                    currency="USD", gross_amount=Decimal("-10"), fodee_fee=Decimal("-1"), restaurant_payable=Decimal("-9"))
    with pytest.raises(DomainError):
        create_batch(priced.branch.restaurant, admin)
    assert SettlementDetail.objects.filter(batch__isnull=True).count() == 1  # still unbatched


def test_student_reapply_after_expiry_and_admin_sees_applicant(student, admin, auth):
    from django.utils import timezone

    from apps.customers.models import StudentVerification
    v = StudentVerification.objects.filter(user=student).first()
    if v is None:
        v = StudentVerification.objects.create(user=student, method="student_id", institution="ASU", student_id_reference="S-1", status="approved",
                                               expires_at=timezone.now() + timezone.timedelta(days=30))
    v.status, v.expires_at = "approved", timezone.now() + timezone.timedelta(days=30)
    v.save()
    c = auth(student)
    body = {"method": "student_id", "institution": "ASU", "student_id_reference": "S-1"}
    assert c.post("/api/v1/students/verifications/", body, format="json").status_code == 400  # still active
    v.expires_at = timezone.now() - timezone.timedelta(days=1)
    v.save()
    assert c.get("/api/v1/students/verifications/status/").data["verified"] is False  # expired = not active
    assert c.post("/api/v1/students/verifications/", body, format="json").status_code == 201
    row = auth(admin).get("/api/v1/students/verifications/").data["results"][0]
    assert row["applicant_email"] and row["student_id_reference"]
    assert "applicant_email" in c.get("/api/v1/students/verifications/").data["results"][0]


def test_admin_selects_existing_owner_account(admin, auth, customer, phoenix):
    c = auth(admin)
    r = c.post("/api/v1/restaurants/", {"name": "Select Cafe", "owner_id": customer.id}, format="json")
    assert r.status_code == 201, r.data
    customer.refresh_from_db()
    assert customer.role == "restaurant_owner" and r.data["owner"] == customer.id
    bad = c.post("/api/v1/restaurants/", {"name": "Admin Cafe", "owner_id": admin.id}, format="json")
    assert bad.status_code == 400


def test_razorpay_refund_events_and_provider_errors(monkeypatch, settings):
    gw = gateways.RazorpayGateway()
    sig = lambda b: hmac.new(RZP_SECRET.encode(), b, hashlib.sha256).hexdigest()  # noqa: E731
    pay = type("P", (), {"provider_payment_id": "pay_1", "amount": Decimal("500"), "currency": "INR"})
    refunds = {}
    client = type("C", (), {"payment": type("Pm", (), {"refund": staticmethod(lambda pid, d: refunds.setdefault("r", {"id": "rfnd_1", "status": "pending"}))})})
    monkeypatch.setattr(gateways.RazorpayGateway, "_client", lambda self: client)
    assert gw.refund(pay, Decimal("100"), "k") == ("rfnd_1", "pending")
    for kind, want in (("refund.processed", "refund.succeeded"), ("refund.failed", "refund.failed"), ("refund.created", None)):
        body = json.dumps({"event": kind, "payload": {"refund": {"entity": {"id": "rfnd_1", "payment_id": "pay_1", "amount": 10000, "currency": "INR"}}}}).encode()
        assert gw.verify_signature(body, sig(body))
        ev = gw.parse_event(body, {"X-Razorpay-Event-Id": "x"})
        assert (ev or {}).get("type") == want
    failed = json.dumps({"event": "payment.failed", "payload": {"payment": {"entity": {"id": "p", "order_id": "o", "error_description": "bank declined"}}}}).encode()
    assert gw.parse_event(failed)["type"] == "payment.failed"
    assert gw.parse_event(json.dumps({"event": "order.paid"}).encode()) is None
    unpaid = type("P", (), {"provider_payment_id": "", "amount": 1, "currency": "INR"})
    with pytest.raises(DomainError):
        gw.refund(unpaid, Decimal("1"), "k")


def test_stripe_async_and_expiry_events_and_refund_guard():
    gw = gateways.StripeGateway()
    obj = {"id": "cs_1", "payment_status": "unpaid", "amount_total": 100, "currency": "usd"}

    def ev(kind, o):
        return gw.parse_event(json.dumps({"id": "e", "type": kind, "data": {"object": o}}).encode())

    assert ev("checkout.session.completed", obj) is None  # async method still pending
    assert ev("checkout.session.async_payment_succeeded", {**obj, "payment_status": "paid"})["type"] == "payment.succeeded"
    assert ev("checkout.session.async_payment_failed", obj)["type"] == "payment.failed"
    assert ev("checkout.session.expired", obj)["type"] == "payment.failed"
    assert ev("refund.updated", {"id": "re", "status": "pending", "payment_intent": "pi", "amount": 1, "currency": "usd"}) is None
    assert ev("customer.created", {}) is None
    with pytest.raises(DomainError):
        gw.refund(type("P", (), {"provider_payment_id": "", "amount": 1, "currency": "USD"}), Decimal("1"), "k")
    assert not gw.verify_signature(b"{}", "garbage")
