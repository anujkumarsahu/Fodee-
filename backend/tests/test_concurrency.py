"""Real parallel requests against PostgreSQL: the same action fired many times at once must happen exactly once.
Skipped on SQLite (it serialises writers). Run: pytest --ds=config.settings.test_pg tests/test_concurrency.py"""
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from django.db import connection, connections
from rest_framework.test import APIClient

from apps.billing.services import create_bill, price_bill
from apps.payments.gateways import MockGateway
from apps.payments.models import PaymentRefund, PaymentTransaction
from apps.payments.services import create_refund, initiate_payment, process_webhook
from apps.settlements.models import SettlementDetail
from apps.support.models import SupportTicket
from apps.system.models import User
from common.exceptions import DomainError

pytestmark = [pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(connection.vendor != "postgresql", reason="needs PostgreSQL row locks")]
N = 8


def parallel(fn, n=N):
    def run(i):
        try:
            return fn(i)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(n) as ex:
        return list(ex.map(run, range(n)))


@pytest.fixture
def paid(branch, menu, customer, make_rule, default_fee):
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    bill = create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 2}], branch.restaurant.owner)
    bill = price_bill(bill, customer)
    p = initiate_payment(bill, customer, "k-1")
    body = json.dumps({"event_id": "e0", "type": "payment.succeeded", "provider_reference": p.provider_reference,
                       "amount": str(p.amount), "currency": p.currency}).encode()
    process_webhook("mock", body, MockGateway.sign(body))
    p.refresh_from_db()
    return p


def test_same_webhook_delivered_in_parallel_settles_once(branch, menu, customer, make_rule, default_fee):
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}], branch.restaurant.owner), customer)
    p = initiate_payment(bill, customer, "k-2")
    body = json.dumps({"event_id": "evt-race", "type": "payment.succeeded", "provider_reference": p.provider_reference,
                       "amount": str(p.amount), "currency": p.currency}).encode()
    sig = MockGateway.sign(body)

    def deliver(_):
        try:
            return process_webhook("mock", body, sig)["status"]
        except DomainError as e:
            return e.code if hasattr(e, "code") else "error"

    results = parallel(deliver)
    assert results.count("succeeded") == 1
    assert SettlementDetail.objects.filter(payment=p).count() == 1
    p.refresh_from_db()
    assert p.status == "successful"


def test_same_refund_key_in_parallel_refunds_once(paid, admin):
    def go(_):
        return create_refund(paid, Decimal("10"), "dup", admin, "same-key").pk

    ids = set(parallel(go))
    assert len(ids) == 1 and PaymentRefund.objects.filter(payment=paid).count() == 1
    paid.refresh_from_db()
    assert paid.refunded_amount == Decimal("10.00")


def test_different_refunds_cannot_exceed_the_payment(paid, admin):
    def go(i):
        try:
            create_refund(paid, paid.amount, "all", admin, f"k-{i}")
            return 1
        except DomainError:
            return 0

    assert sum(parallel(go)) == 1  # only one full refund can ever succeed
    paid.refresh_from_db()
    assert paid.refunded_amount == paid.amount


def test_one_live_payment_per_bill_under_parallel_checkout(branch, menu, customer, make_rule, default_fee):
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"))
    bill = price_bill(create_bill(branch, [{"menu_item_id": menu["burger"].id, "quantity": 1}], branch.restaurant.owner), customer)
    parallel(lambda i: _try(lambda: initiate_payment(bill, customer, f"par-{i}")))
    assert PaymentTransaction.objects.filter(bill=bill, status__in=["initiated", "pending"]).count() == 1


def _try(f):
    try:
        return f()
    except DomainError:
        return None


def test_parallel_registration_creates_one_account():
    body = {"email": "race@example.com", "password": "Strong-Pass-123!", "confirm_password": "Strong-Pass-123!", "full_name": "R", "accept_terms": True}
    parallel(lambda i: APIClient().post("/api/v1/auth/register/", body, format="json").status_code)
    assert User.objects.filter(email__iexact="race@example.com").count() == 1


def test_parallel_support_double_submit_creates_one_ticket(customer):
    def go(_):
        c = APIClient()
        c.force_authenticate(customer)
        return c.post("/api/v1/support/tickets/", {"subject": "Help me", "category": "other", "message": "x"}, format="json").status_code

    codes = parallel(go)
    assert SupportTicket.objects.filter(user=customer).count() == 1 and 500 not in codes
