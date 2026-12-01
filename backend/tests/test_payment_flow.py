import json
import hashlib
import hmac
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import stripe
from django.test import override_settings

from apps.billing.models import Bill
from apps.billing.services import create_bill, price_bill
from apps.payments.gateways import GatewayIntent, GatewayRefund, MockGateway, RazorpayGateway, StripeGateway
from apps.payments.models import PaymentRefund, PaymentTransaction
from apps.payments.services import create_refund, initiate_payment, process_webhook
from apps.settlements.models import ServiceChargeRule, SettlementBatch, SettlementDetail
from apps.settlements.services import create_batch, set_batch_status
from common.exceptions import DomainError

pytestmark = pytest.mark.django_db


def hook(payment, type_="payment.succeeded", event_id="evt_1", amount=None, currency=None):
    body = json.dumps({
        "event_id": event_id, "type": type_, "provider_reference": payment.provider_reference,
        "amount": str(amount if amount is not None else payment.amount), "currency": currency or payment.currency,
    }).encode()
    return body, MockGateway.sign(body)


@pytest.fixture
def priced(branch, menu, customer, make_rule, default_fee):
    """Spec 17.2 style: $100 food, 20% off, 10% tax => customer pays $88."""
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    staff = branch.restaurant.owner
    bill = create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}, {"menu_item_id": menu["fries"].id, "quantity": 2}], staff)
    return price_bill(bill, customer)


def pay(priced, customer, key="k1"):
    return initiate_payment(priced, customer, key)


def test_bill_prices_items_from_the_database_not_the_client(branch, menu, owner):
    bill = create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 2, "unit_price": "0.01"}], owner)
    assert bill.subtotal == Decimal("120.00")


def test_bill_rejects_item_from_another_branch_and_bad_input(branch, menu, owner, restaurant, phoenix):
    from apps.menus.models import MenuCategory, MenuItem
    from apps.restaurants.models import RestaurantBranch

    other = RestaurantBranch.objects.create(restaurant=restaurant, city=phoenix, name="Other", address="x")
    foreign = MenuItem.objects.create(category=MenuCategory.objects.create(branch=other, name="C"), name="Z", price=Decimal("5"))
    with pytest.raises(DomainError):
        create_bill(branch, [{"menu_item_id": foreign.id}], owner)
    with pytest.raises(DomainError):
        create_bill(branch, [], owner)
    with pytest.raises(DomainError):
        create_bill(branch, [{"name": "Soup", "unit_price": "-3"}], owner)
    with pytest.raises(DomainError):
        create_bill(branch, [{"name": "Soup", "unit_price": "3", "quantity": 0}], owner)


def test_price_bill_totals_and_snapshot(priced):
    assert priced.subtotal == Decimal("100.00")
    assert priced.discount_total == Decimal("20.00")
    assert priced.discounted_subtotal == Decimal("80.00")
    assert priced.tax_total == Decimal("8.00")          # tax on the discounted subtotal
    assert priced.total_payable == Decimal("88.00")
    assert priced.status == Bill.Status.PRICED
    assert priced.pricing_snapshot["applied"][0]["rule_name"] == "Happy"
    assert priced.discounts.count() == 1


def test_another_customer_cannot_claim_a_priced_bill(priced, student):
    with pytest.raises(DomainError):
        price_bill(priced, student)


def test_full_payment_and_settlement(priced, customer):
    p = pay(priced, customer)
    assert p.status == PaymentTransaction.Status.PENDING and p.amount == Decimal("88.00")
    result = process_webhook("mock", *hook(p))
    assert result["status"] == "succeeded"
    p.refresh_from_db(); priced.refresh_from_db()
    assert p.status == "successful" and priced.status == "paid" and priced.paid_at
    line = SettlementDetail.objects.get(payment=p)
    # Spec 17.2: customer pays 88, Fodee charge 8 (10% of the 80 discounted subtotal), restaurant gets 80
    assert (line.gross_amount, line.fodee_fee, line.restaurant_payable) == (Decimal("88.00"), Decimal("8.00"), Decimal("80.00"))
    assert priced.discount_usages.count() == 1


def test_webhook_is_idempotent(priced, customer):
    p = pay(priced, customer)
    body = hook(p)
    assert process_webhook("mock", *body)["status"] == "succeeded"
    assert process_webhook("mock", *body)["status"] == "duplicate"
    # a different event id for an already-paid payment must not double-settle either
    assert process_webhook("mock", *hook(p, event_id="evt_2"))["status"] == "succeeded"
    assert SettlementDetail.objects.filter(payment=p).count() == 1
    assert priced.discount_usages.count() == 1


def test_webhook_rejects_bad_signature_and_garbage(priced, customer):
    p = pay(priced, customer)
    body, _ = hook(p)
    with pytest.raises(DomainError) as e:
        process_webhook("mock", body, "deadbeef")
    assert e.value.code == "bad_signature"
    with pytest.raises(DomainError):
        process_webhook("mock", b"not json", MockGateway.sign(b"not json"))
    p.refresh_from_db()
    assert p.status == "pending"


def test_webhook_amount_mismatch_never_marks_paid(priced, customer):
    p = pay(priced, customer)
    with pytest.raises(DomainError) as e:
        process_webhook("mock", *hook(p, amount="1.00"))
    assert e.value.code == "amount_mismatch"
    with pytest.raises(DomainError):
        process_webhook("mock", *hook(p, event_id="evt_9", currency="INR"))
    p.refresh_from_db(); priced.refresh_from_db()
    assert p.status == "pending" and priced.status == "priced"
    assert not SettlementDetail.objects.exists()


def test_failed_payment_leaves_bill_payable_again(priced, customer):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p, "payment.failed"))
    p.refresh_from_db()
    assert p.status == "failed"
    p2 = initiate_payment(priced, customer, "k2")
    assert p2.id != p.id and p2.status == "pending"


def test_initiate_is_idempotent_and_one_live_payment_per_bill(priced, customer):
    a = pay(priced, customer, "same")
    assert pay(priced, customer, "same").id == a.id
    assert pay(priced, customer, "different").id == a.id   # still the single in-flight payment
    assert PaymentTransaction.objects.count() == 1
    with pytest.raises(DomainError):
        initiate_payment(priced, customer, "")


def test_stripe_checkout_intent_is_hosted_and_idempotent(monkeypatch):
    create_session = Mock(return_value={"id": "cs_test_123", "url": "https://checkout.stripe.test/session"})
    monkeypatch.setattr(stripe.checkout.Session, "create", create_session)
    with override_settings(
        STRIPE_SECRET_KEY="sk_test_value",
        STRIPE_WEBHOOK_SECRET="whsec_test_value",
        STRIPE_PAYMENT_METHOD_TYPES=[],
        FRONTEND_URL="https://fodee.test",
    ):
        intent = StripeGateway().create_intent(
            Decimal("88.00"), "USD", {"payment_id": 45, "bill_number": "FD-45"}, "checkout-key",
        )

    assert intent == GatewayIntent("cs_test_123", "https://checkout.stripe.test/session")
    args = create_session.call_args.kwargs
    assert args["idempotency_key"] == "checkout-key"
    assert args["line_items"][0]["price_data"]["unit_amount"] == 8800
    assert args["success_url"] == "https://fodee.test/payment/success?payment=45"


def test_payment_intent_retry_reuses_persisted_request_after_provider_error(priced, customer, monkeypatch):
    priced.branch.city.payment_provider = "stripe"
    priced.branch.city.save(update_fields=["payment_provider"])
    calls = []

    def create_intent(self, amount, currency, metadata=None, idempotency_key=""):
        calls.append((metadata["payment_id"], idempotency_key))
        if len(calls) == 1:
            raise DomainError("Provider temporarily unavailable.", "provider_error")
        return GatewayIntent(reference="cs_retry_123", checkout_url="https://checkout.stripe.test/retry")

    monkeypatch.setattr(StripeGateway, "create_intent", create_intent)
    with pytest.raises(DomainError):
        initiate_payment(priced, customer, "retryable-checkout")
    pending = PaymentTransaction.objects.get(idempotency_key="retryable-checkout")
    assert pending.status == PaymentTransaction.Status.INITIATED

    retried = initiate_payment(priced, customer, "retryable-checkout")
    assert retried.id == pending.id
    assert retried.provider_reference == "cs_retry_123"
    assert retried.checkout_url == "https://checkout.stripe.test/retry"
    assert calls[0] == calls[1]


def test_razorpay_checkout_creates_minor_unit_order_and_returns_public_key(monkeypatch):
    create_order = Mock(return_value={"id": "order_test_123", "amount": 8800, "currency": "INR"})
    client = SimpleNamespace(order=SimpleNamespace(create=create_order))
    monkeypatch.setattr(RazorpayGateway, "_client", lambda self: client)
    with override_settings(RAZORPAY_KEY_ID="rzp_test_public", RAZORPAY_KEY_SECRET="secret", RAZORPAY_WEBHOOK_SECRET="hook"):
        intent = RazorpayGateway().create_intent(
            Decimal("88.00"), "INR", {"payment_id": 45, "bill_number": "FD-45"}, "razorpay-key",
        )

    order_args = create_order.call_args
    assert order_args.args[0]["amount"] == 8800
    assert order_args.args[0]["payment_capture"] == 1
    assert order_args.kwargs["headers"] == {"X-Idempotency-Key": "razorpay-key"}
    assert intent.reference == "order_test_123"
    assert intent.checkout_data["key"] == "rzp_test_public"


def test_razorpay_captured_webhook_is_verified_and_confirms_matching_payment(priced, customer):
    priced.currency = "INR"
    priced.save(update_fields=["currency"])
    payment = pay(priced, customer)
    payment.provider = "razorpay"
    payment.provider_reference = "order_test_123"
    payment.save(update_fields=["provider", "provider_reference"])
    payload = {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {
            "id": "pay_test_123", "order_id": payment.provider_reference,
            "amount": 8800, "currency": "INR",
        }}},
    }
    body = json.dumps(payload).encode()
    signature = hmac.new(b"razorpay-webhook-secret", body, hashlib.sha256).hexdigest()

    with override_settings(RAZORPAY_WEBHOOK_SECRET="razorpay-webhook-secret"):
        result = process_webhook("razorpay", body, signature, "evt_razorpay_1")

    payment.refresh_from_db()
    assert result["status"] == "succeeded"
    assert payment.status == PaymentTransaction.Status.SUCCESSFUL
    assert payment.provider_payment_reference == "pay_test_123"


def test_stripe_webhook_maps_paid_checkout_and_rejects_invalid_signatures():
    event = {
        "id": "evt_stripe_1",
        "type": "checkout.session.completed",
        "data": {"object": {
            "id": "cs_test_123", "payment_intent": "pi_test_123", "payment_status": "paid",
            "amount_total": 8800, "currency": "usd",
        }},
    }
    body = json.dumps(event).encode()
    timestamp = int(time.time())
    secret = "whsec_test"
    digest = hmac.new(secret.encode(), str(timestamp).encode() + b"." + body, hashlib.sha256).hexdigest()
    signature = f"t={timestamp},v1={digest}"
    with override_settings(STRIPE_SECRET_KEY="sk_test", STRIPE_WEBHOOK_SECRET="whsec_test"):
        normalized = StripeGateway().parse_webhook(body, signature)
        with pytest.raises(DomainError):
            StripeGateway().parse_webhook(body, "invalid")

    assert normalized["event_type"] == "payment.succeeded"
    assert normalized["provider_reference"] == "cs_test_123"
    assert normalized["provider_payment_reference"] == "pi_test_123"
    assert normalized["amount"] == "88"


def test_idempotency_key_cannot_be_reused_by_someone_else(priced, customer, student):
    pay(priced, customer, "shared")
    with pytest.raises(DomainError):
        initiate_payment(priced, student, "shared")


def test_cannot_pay_unpriced_or_paid_bill(branch, menu, owner, customer, priced):
    fresh = create_bill(branch, [{"menu_item_id": menu["fries"].id}], owner)
    with pytest.raises(DomainError):
        initiate_payment(fresh, customer, "x")
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    priced.refresh_from_db()
    with pytest.raises(DomainError):
        initiate_payment(priced, customer, "again")


def test_paid_bill_is_never_repriced(priced, customer, make_rule, branch):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    make_rule(branch, name="Bigger", value=Decimal("50"))
    priced.refresh_from_db()
    with pytest.raises(DomainError):
        price_bill(priced, customer)
    priced.refresh_from_db()
    assert priced.total_payable == Decimal("88.00")


def test_commission_change_does_not_touch_completed_transactions(priced, customer, restaurant):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    ServiceChargeRule.objects.update(is_active=False)
    ServiceChargeRule.objects.create(restaurant=restaurant, percentage=Decimal("25"), basis="total_payable")
    line = SettlementDetail.objects.get(payment=p)
    assert line.fodee_fee == Decimal("8.00") and line.fee_snapshot["percentage"] == "10.00"


def test_restaurant_specific_rule_beats_global_and_fixed_amount_applies(branch, menu, owner, customer, restaurant, default_fee, make_rule):
    make_rule(branch, value=Decimal("25"))  # $80 original -> $60 after discount
    ServiceChargeRule.objects.create(restaurant=restaurant, percentage=Decimal("5"), fixed_amount=Decimal("1.00"), basis="original_subtotal")
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id}, {"menu_item_id": menu["fries"].id}], owner), customer)
    assert (bill.subtotal, bill.discounted_subtotal) == (Decimal("80.00"), Decimal("60.00"))
    p = pay(bill, customer)
    process_webhook("mock", *hook(p))
    # restaurant rule (not the global 10%) on the ORIGINAL subtotal: 5% of 80 + 1.00 = 5.00
    assert SettlementDetail.objects.get(payment=p).fodee_fee == Decimal("5.00")


def test_default_fee_applies_when_no_rule_configured(priced, customer):
    ServiceChargeRule.objects.all().delete()
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    assert SettlementDetail.objects.get(payment=p).fodee_fee == Decimal("8.00")


def test_partial_then_full_refund_adjusts_settlement(priced, customer, admin):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    create_refund(p, Decimal("44.00"), "half", admin, "refund-half")
    p.refresh_from_db()
    assert p.status == "partially_refunded" and p.refunded_amount == Decimal("44.00")
    adj = SettlementDetail.objects.get(payment=p, entry_type="refund_adjustment")
    assert (adj.gross_amount, adj.fodee_fee, adj.restaurant_payable) == (Decimal("-44.00"), Decimal("-4.00"), Decimal("-40.00"))
    with pytest.raises(DomainError):
        create_refund(p, Decimal("44.01"), "too much", admin, "refund-too-much")
    create_refund(p, Decimal("44.00"), "rest", admin, "refund-rest")
    p.refresh_from_db()
    assert p.status == "refunded"
    net = sum(d.restaurant_payable for d in SettlementDetail.objects.filter(payment=p))
    assert net == Decimal("0.00")
    with pytest.raises(DomainError):
        create_refund(p, Decimal("1"), "again", admin, "refund-after-full")


def test_pending_provider_refund_only_adjusts_ledger_after_verified_webhook(priced, customer, admin, monkeypatch):
    priced.currency = "INR"
    priced.save(update_fields=["currency"])
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    p.provider = "razorpay"
    p.provider_payment_reference = "pay_test_456"
    p.save(update_fields=["provider", "provider_payment_reference"])
    monkeypatch.setattr(
        RazorpayGateway,
        "refund",
        lambda *args: GatewayRefund(reference="rf_test_456", status="pending"),
    )

    pending = create_refund(p, Decimal("44.00"), "wait for settlement", admin, "pending-refund")
    p.refresh_from_db()
    assert pending.status == PaymentRefund.Status.PENDING
    assert p.refunded_amount == Decimal("0.00")
    assert SettlementDetail.objects.filter(payment=p, entry_type="refund_adjustment").count() == 0
    with pytest.raises(DomainError):
        create_refund(p, Decimal("44.01"), "too much pending", admin, "too-large-refund")

    body = json.dumps({
        "event": "refund.processed",
        "payload": {"refund": {"entity": {
            "id": "rf_test_456", "payment_id": "pay_test_456", "amount": 4400,
        }}},
    }).encode()
    signature = hmac.new(b"razorpay-webhook-secret", body, hashlib.sha256).hexdigest()
    with override_settings(RAZORPAY_WEBHOOK_SECRET="razorpay-webhook-secret"):
        result = process_webhook("razorpay", body, signature, "evt_refund_456")

    pending.refresh_from_db(); p.refresh_from_db()
    assert result["status"] == PaymentRefund.Status.SUCCEEDED
    assert pending.status == PaymentRefund.Status.SUCCEEDED
    assert p.refunded_amount == Decimal("44.00")
    assert SettlementDetail.objects.filter(payment=p, entry_type="refund_adjustment").count() == 1


def test_refund_idempotency_replays_existing_refund_and_rejects_changed_request(priced, customer, admin):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))

    first = create_refund(p, Decimal("10.00"), "duplicate request", admin, "same-refund-key")
    replay = create_refund(p, Decimal("10.00"), "duplicate request", admin, "same-refund-key")

    assert replay.id == first.id
    assert PaymentRefund.objects.filter(payment=p).count() == 1
    assert SettlementDetail.objects.filter(payment=p, entry_type="refund_adjustment").count() == 1
    with pytest.raises(DomainError) as error:
        create_refund(p, Decimal("11.00"), "changed request", admin, "same-refund-key")
    assert error.value.code == "idempotency_conflict"


def test_refund_only_adjustment_carries_forward_until_it_can_be_offset(priced, customer, admin, branch, menu, restaurant):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    initial_batch = create_batch(restaurant, admin)
    assert initial_batch.total_payable == Decimal("80.00")

    create_refund(p, Decimal("44.00"), "after payout batch", admin, "post-batch-refund")
    with pytest.raises(DomainError) as error:
        create_batch(restaurant, admin)
    assert error.value.code == "non_positive_settlement"
    assert SettlementBatch.objects.count() == 1
    adjustment = SettlementDetail.objects.get(payment=p, entry_type="refund_adjustment")
    assert adjustment.batch is None

    new_bill = create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 5}], branch.restaurant.owner)
    next_payment = pay(price_bill(new_bill, customer), customer, "payment-after-refund")
    process_webhook("mock", *hook(next_payment, event_id="evt_after_refund"))
    recovered_batch = create_batch(restaurant, admin)
    assert recovered_batch.total_payable == Decimal("200.00")
    assert recovered_batch.details.count() == 2


def test_refund_requires_successful_payment(priced, customer, admin):
    p = pay(priced, customer)
    with pytest.raises(DomainError):
        create_refund(p, Decimal("1"), "", admin, "not-successful")


def test_settlement_batch_lifecycle(priced, customer, admin, restaurant):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    batch = create_batch(restaurant, admin)
    assert batch.total_payable == Decimal("80.00") and batch.details.count() == 1
    with pytest.raises(DomainError):
        create_batch(restaurant, admin)   # nothing left to settle
    with pytest.raises(DomainError):
        set_batch_status(batch, "completed", admin)  # must go through processing
    set_batch_status(batch, "processing", admin)
    set_batch_status(batch, "completed", admin, payout_reference="PAYOUT-1")
    set_batch_status(batch, "reconciled", admin)
    batch.refresh_from_db()
    assert batch.status == "reconciled" and batch.payout_reference == "PAYOUT-1"


def test_instant_payout_mode_splits_fee_and_restaurant_share_at_payment_time(priced, customer, settings):
    settings.FODEE_PAYOUT_MODE = "instant"
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    line = SettlementDetail.objects.get(payment=p)
    assert (line.fodee_fee, line.restaurant_payable) == (Decimal("8.00"), Decimal("80.00"))
    assert line.batch and line.batch.status == "processing" and line.batch.total_payable == Decimal("80.00")
    assert line.batch.payout_reference == f"AUTO-{p.id}"
    # replayed webhook must not create a second payout
    process_webhook("mock", *hook(p))
    assert SettlementBatch.objects.count() == 1


def test_batch_mode_is_default_and_leaves_lines_unbatched(priced, customer):
    p = pay(priced, customer)
    process_webhook("mock", *hook(p))
    assert SettlementDetail.objects.get(payment=p).batch is None
