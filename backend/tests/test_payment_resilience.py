"""Delay, loss and abuse around payments: late/lost webhooks, provider outages, polling, scheduler, oversized or forged calls."""
import json
import time
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.billing.services import create_bill, price_bill
from apps.payments import gateways
from apps.payments.gateways import MockGateway
from apps.payments.models import PaymentTransaction, PaymentWebhookEvent
from apps.payments.services import initiate_payment, process_webhook, reconcile_pending, refresh_payment
from apps.settlements.models import SettlementDetail
from common.exceptions import DomainError

pytestmark = pytest.mark.django_db
V = "/api/v1"


@pytest.fixture
def pending(branch, menu, customer, make_rule, default_fee):
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}], branch.restaurant.owner), customer)
    return initiate_payment(bill, customer, "k-res")


def age(p, **kw):
    PaymentTransaction.objects.filter(pk=p.pk).update(created_at=timezone.now() - timedelta(**kw))


def poll_says(monkeypatch, result):
    monkeypatch.setattr(gateways.MockGateway, "fetch_status", lambda self, payment: result(payment) if callable(result) else result)


def paid_event(p, amount=None, currency=None):
    return {"event_id": f"poll-{p.provider_reference}", "type": "payment.succeeded", "reference": p.provider_reference, "payment_ref": "pay_x",
            "amount": str(amount or p.amount), "currency": currency or p.currency}


def test_lost_webhook_is_recovered_by_asking_the_provider(pending, monkeypatch):
    age(pending, minutes=5)
    poll_says(monkeypatch, paid_event)
    p = refresh_payment(pending)
    assert p.status == "successful" and SettlementDetail.objects.filter(payment=p).count() == 1
    refresh_payment(p)  # repeating changes nothing
    assert SettlementDetail.objects.filter(payment=p).count() == 1


def test_fresh_payment_is_not_polled_yet(pending, monkeypatch):
    poll_says(monkeypatch, lambda p: pytest.fail("provider must not be called inside the grace period"))
    assert refresh_payment(pending).status == "pending"


def test_polled_wrong_amount_never_confirms(pending, monkeypatch):
    age(pending, minutes=5)
    poll_says(monkeypatch, lambda p: paid_event(p, amount="1.00"))
    with pytest.raises(DomainError):
        refresh_payment(pending)
    pending.refresh_from_db()
    assert pending.status == "pending"


def test_provider_outage_leaves_payment_pending_and_retries_later(pending, monkeypatch):
    age(pending, minutes=5)
    poll_says(monkeypatch, None)  # provider unreachable / still pending
    assert refresh_payment(pending).status == "pending"
    poll_says(monkeypatch, paid_event)
    assert refresh_payment(pending).status == "successful"


def test_abandoned_and_expired_payments_are_released(pending, monkeypatch):
    poll_says(monkeypatch, None)
    age(pending, hours=25)
    assert refresh_payment(pending).status == "failed"  # bill is payable again
    p2 = PaymentTransaction.objects.create(bill=pending.bill, customer=pending.customer, provider="mock", provider_reference="init_x",
                                           idempotency_key="stale", amount=pending.amount, currency=pending.currency, status="initiated")
    age(p2, minutes=45)
    assert refresh_payment(p2).status == "failed"


def test_late_failure_cannot_undo_a_success_and_late_success_beats_failure(pending, monkeypatch):
    def hook(evt_id, typ, ref, **extra):
        body = json.dumps({"event_id": evt_id, "type": typ, "provider_reference": ref, **extra}).encode()
        return process_webhook("mock", body, MockGateway.sign(body))

    hook("e1", "payment.succeeded", pending.provider_reference, amount=str(pending.amount), currency=pending.currency)
    hook("e2", "payment.failed", pending.provider_reference)  # arrives late, out of order
    pending.refresh_from_db()
    assert pending.status == "successful"


def test_reconcile_job_settles_many_and_reports(pending, monkeypatch):
    age(pending, minutes=5)
    poll_says(monkeypatch, paid_event)
    out = reconcile_pending()
    assert out == {"checked": 1, "succeeded": 1, "failed": 0}
    assert reconcile_pending()["checked"] == 0


def test_status_polling_by_customer_is_rate_limited_to_the_provider(pending, auth, customer, monkeypatch):
    cache.clear()
    age(pending, minutes=5)
    calls = []
    poll_says(monkeypatch, lambda p: calls.append(1))
    c = auth(customer)
    for _ in range(5):
        assert c.get(f"{V}/payments/{pending.id}/").status_code == 200
    assert len(calls) == 1  # five polls, one provider call


def test_reconcile_endpoint_needs_the_secret(api, settings, pending, monkeypatch):
    assert api.post(f"{V}/payments/reconcile/").status_code == 403  # disabled by default
    settings.FODEE_CRON_SECRET = "s3cret-value"
    assert api.post(f"{V}/payments/reconcile/", HTTP_X_CRON_SECRET="wrong").status_code == 403
    assert api.post(f"{V}/payments/reconcile/", HTTP_X_CRON_SECRET="s3cret-value").status_code == 200


def test_webhook_abuse_forged_oversized_wrong_method_and_no_secret_leak(api, pending, settings):
    url = f"{V}/payments/webhooks/mock/"
    r = api.post(url, data=b"{}", content_type="application/json", HTTP_X_FODEE_SIGNATURE="deadbeef")
    assert r.status_code == 400 and settings.PAYMENT_WEBHOOK_SECRETS["mock"] not in r.content.decode()
    assert api.post(url, data=b"x" * (300 * 1024), content_type="application/json").status_code == 413
    assert api.get(url).status_code == 405
    assert api.post(f"{V}/payments/webhooks/nope/", data=b"{}", content_type="application/json").status_code == 400
    assert api.post(url, data=b"{}", content_type="application/json").status_code == 400  # missing signature
    for _ in range(300):  # many bad calls are never throttled into blocking genuine provider retries
        if api.post(url, data=b"{}", content_type="application/json").status_code == 429:
            pytest.fail("webhook should not be per-IP throttled")


def test_mismatched_amount_is_recorded_for_review(pending):
    body = json.dumps({"event_id": "bad-1", "type": "payment.succeeded", "provider_reference": pending.provider_reference, "amount": "0.01", "currency": "USD"}).encode()
    with pytest.raises(DomainError):
        process_webhook("mock", body, MockGateway.sign(body))
    ev = PaymentWebhookEvent.objects.get(event_id="bad-1")
    assert ev.processed and "REJECTED" in ev.outcome


def test_provider_outage_at_checkout_is_a_clean_error_not_a_crash(branch, menu, customer, make_rule, default_fee, monkeypatch):
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}], branch.restaurant.owner), customer)

    def down(self, **kw):
        raise DomainError("The payment provider could not start checkout. Please try again.", "provider_error")

    monkeypatch.setattr(gateways.MockGateway, "create_checkout", down)
    t0 = time.time()
    with pytest.raises(DomainError):
        initiate_payment(bill, customer, "outage")
    assert time.time() - t0 < 2
    monkeypatch.undo()
    assert initiate_payment(bill, customer, "outage").status == "pending"


def test_slow_provider_times_out_instead_of_hanging_a_worker(branch, menu, customer, make_rule, default_fee, monkeypatch, settings):
    """A real HTTP server that never answers: Razorpay checkout must fail fast with a clean error."""
    import http.server
    import threading

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            time.sleep(3)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET, settings.RAZORPAY_WEBHOOK_SECRET = "k", "s", "w"
    monkeypatch.setattr(gateways.RazorpayAPI, "BASE", f"http://127.0.0.1:{srv.server_address[1]}")
    monkeypatch.setattr(gateways, "PROVIDER_TIMEOUT", (1, 0.5))
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    branch.city.payment_provider = "razorpay"
    branch.city.save()
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}], branch.restaurant.owner), customer)
    t0 = time.time()
    with pytest.raises(DomainError) as e:
        initiate_payment(bill, customer, "slow")
    srv.shutdown()
    assert e.value.code == "provider_error" and time.time() - t0 < 2.5
    assert PaymentTransaction.objects.get(idempotency_key="slow").status == "initiated"  # attempt kept for retry
