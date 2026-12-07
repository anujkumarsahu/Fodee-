"""Payment gateway abstraction. The provider is chosen per city (data, not code).

Rules that hold for every provider:
* A payment is confirmed ONLY by a signed webhook, verified over the raw request body.
* Fodee never receives or stores card, UPI or bank credentials; the provider's hosted page collects them.
* Every gateway turns its own webhook format into the same normalised event (see ``parse_event``), so the
  payment service has one code path and no provider-specific conditions.
"""
import hashlib
import hmac
import json
import time
import uuid
from decimal import Decimal

import requests
from django.conf import settings

from common.exceptions import DomainError

ZERO_DECIMAL = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF"}
THREE_DECIMAL = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}


def to_minor(amount, currency) -> int:
    """Major units -> the provider's smallest unit, by the currency's real exponent."""
    exp = 0 if currency.upper() in ZERO_DECIMAL else 3 if currency.upper() in THREE_DECIMAL else 2
    return int((Decimal(str(amount)) * (10 ** exp)).to_integral_value())


def from_minor(value, currency) -> Decimal:
    exp = 0 if currency.upper() in ZERO_DECIMAL else 3 if currency.upper() in THREE_DECIMAL else 2
    return Decimal(int(value)) / (10 ** exp)


PROVIDER_TIMEOUT = (3.05, 10)  # (connect, read) seconds. A slow provider must never hold a web worker for long.


class ProviderUnavailable(DomainError):
    pass


class Checkout(dict):
    """What the browser needs to continue: ``reference`` (provider id for the payment attempt), optionally a
    hosted ``url`` to redirect to, and/or public ``data`` for the provider's own checkout widget."""


class BaseGateway:
    name = "base"
    signature_header = "X-Fodee-Signature"

    @classmethod
    def is_configured(cls) -> bool:
        return True

    def create_checkout(self, *, amount, currency, bill, restaurant_name, idempotency_key, customer, payment_id=None) -> Checkout:
        raise NotImplementedError

    def verify_signature(self, raw_body: bytes, signature: str) -> bool:
        raise NotImplementedError

    def parse_event(self, raw_body: bytes, headers=None) -> dict | None:
        """-> {event_id, type, reference?, payment_ref?, amount?, currency?, reason?, refund_ref?}; None = ignore."""
        raise NotImplementedError

    def refund(self, payment, amount, idempotency_key) -> tuple[str, str]:
        """-> (provider refund id, "succeeded" | "pending")."""
        raise NotImplementedError

    def fetch_status(self, payment) -> dict | None:
        """Ask the provider directly what happened (used when a webhook is late or lost). Same shape as parse_event,
        limited to payment.succeeded / payment.failed; None = still pending or unknown."""
        return None


class MockGateway(BaseGateway):
    name = "mock"

    def create_checkout(self, *, amount, currency, bill, restaurant_name, idempotency_key, customer, payment_id=None):
        return Checkout(reference=f"mock_pi_{uuid.uuid4().hex}")

    @staticmethod
    def sign(raw_body: bytes, secret=None) -> str:
        secret = secret or settings.PAYMENT_WEBHOOK_SECRETS["mock"]
        return hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()

    def verify_signature(self, raw_body, signature):
        return bool(signature) and hmac.compare_digest(self.sign(raw_body), signature)

    def parse_event(self, raw_body, headers=None):
        p = json.loads(raw_body)
        return {"event_id": p["event_id"], "type": p["type"], "reference": p["provider_reference"],
                "amount": p.get("amount"), "currency": p.get("currency"), "reason": p.get("reason", ""),
                "refund_ref": p.get("refund_reference")}

    def refund(self, payment, amount, idempotency_key):
        return f"mock_re_{uuid.uuid4().hex}", "succeeded"


# ---------------------------------------------------------------- Stripe (hosted Checkout, USD etc.)
class StripeGateway(BaseGateway):
    name = "stripe"
    signature_header = "Stripe-Signature"
    TOLERANCE_SECONDS = 300

    @classmethod
    def is_configured(cls):
        return bool(settings.STRIPE_SECRET_KEY and settings.STRIPE_WEBHOOK_SECRET)

    def _client(self):
        import stripe
        stripe.api_key = settings.STRIPE_SECRET_KEY
        stripe.max_network_retries = 2  # safe: every create call carries an idempotency key
        stripe.default_http_client = stripe.RequestsClient(timeout=PROVIDER_TIMEOUT[1])
        return stripe

    def create_checkout(self, *, amount, currency, bill, restaurant_name, idempotency_key, customer, payment_id=None):
        stripe = self._client()
        front = settings.FRONTEND_URL
        params = {
            "mode": "payment", "client_reference_id": bill.bill_number, "customer_email": customer.email,
            "line_items": [{"quantity": 1, "price_data": {"currency": currency.lower(), "unit_amount": to_minor(amount, currency),
                            "product_data": {"name": f"Bill {bill.bill_number} at {restaurant_name}"[:120]}}}],
            "metadata": {"bill": bill.bill_number},
            "payment_intent_data": {"metadata": {"bill": bill.bill_number}},
            "success_url": f"{front}/payment/success?payment={payment_id}",
            "cancel_url": f"{front}/payment/success?payment={payment_id}",
        }
        if settings.STRIPE_PAYMENT_METHOD_TYPES:
            params["payment_method_types"] = settings.STRIPE_PAYMENT_METHOD_TYPES
        try:
            session = stripe.checkout.Session.create(idempotency_key=f"checkout-{idempotency_key}", **params)
        except Exception as exc:  # network, auth or invalid-request errors from the provider
            raise DomainError("The payment provider could not start checkout. Please try again.", "provider_error") from exc
        return Checkout(reference=session["id"], url=session["url"])

    def verify_signature(self, raw_body, signature):
        """Stripe scheme: header ``t=<unix>,v1=<hex>``; v1 = HMAC-SHA256(secret, f"{t}.{body}"); reject stale timestamps."""
        try:
            parts = dict(p.split("=", 1) for p in signature.split(",") if "=" in p)
            ts = int(parts["t"])
        except (KeyError, ValueError, AttributeError):
            return False
        if abs(time.time() - ts) > self.TOLERANCE_SECONDS:
            return False
        expected = hmac.new(settings.STRIPE_WEBHOOK_SECRET.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
        candidates = [v for k, v in (p.split("=", 1) for p in signature.split(",") if "=" in p) if k == "v1"]
        return any(hmac.compare_digest(expected, c) for c in candidates)

    def parse_event(self, raw_body, headers=None):
        ev = json.loads(raw_body)
        obj, kind = ev["data"]["object"], ev["type"]
        base = {"event_id": ev["id"]}
        if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            if obj.get("payment_status") != "paid":
                return None  # async method still pending: wait for async_payment_succeeded
            return {**base, "type": "payment.succeeded", "reference": obj["id"], "payment_ref": obj.get("payment_intent") or "",
                    "amount": str(from_minor(obj["amount_total"], obj["currency"].upper())), "currency": obj["currency"].upper()}
        if kind == "checkout.session.async_payment_failed":
            return {**base, "type": "payment.failed", "reference": obj["id"], "reason": "Payment failed at the provider"}
        if kind == "checkout.session.expired":
            return {**base, "type": "payment.failed", "reference": obj["id"], "reason": "Checkout expired"}
        if kind in ("refund.created", "refund.updated"):
            state = {"succeeded": "refund.succeeded", "failed": "refund.failed", "canceled": "refund.failed"}.get(obj.get("status"))
            if not state:
                return None
            return {**base, "type": state, "payment_ref": obj.get("payment_intent") or "", "refund_ref": obj["id"],
                    "amount": str(from_minor(obj["amount"], obj["currency"].upper())), "currency": obj["currency"].upper()}
        return None

    def fetch_status(self, payment):
        try:
            s = self._client().checkout.Session.retrieve(payment.provider_reference)
        except Exception:
            return None  # provider unreachable: try again on the next pass
        if s.get("payment_status") == "paid":
            return {"event_id": f"poll-{payment.provider_reference}", "type": "payment.succeeded", "reference": payment.provider_reference,
                    "payment_ref": s.get("payment_intent") or "", "amount": str(from_minor(s["amount_total"], s["currency"].upper())),
                    "currency": s["currency"].upper()}
        if s.get("status") == "expired":
            return {"event_id": f"poll-{payment.provider_reference}", "type": "payment.failed", "reference": payment.provider_reference, "reason": "Checkout expired"}
        return None

    def refund(self, payment, amount, idempotency_key):
        stripe = self._client()
        if not payment.provider_payment_id:
            raise DomainError("This payment cannot be refunded yet: the provider has not confirmed its payment id.", "not_refundable")
        try:
            r = stripe.Refund.create(payment_intent=payment.provider_payment_id, amount=to_minor(amount, payment.currency),
                                     metadata={"fodee_refund": idempotency_key}, idempotency_key=f"refund-{idempotency_key}")
        except Exception as exc:
            raise DomainError("The payment provider could not process the refund. Try again later.", "provider_error") from exc
        return r["id"], "succeeded" if r["status"] == "succeeded" else "pending"


# ---------------------------------------------------------------- Razorpay (Standard Checkout, INR)
class RazorpayAPI:
    """Minimal Razorpay REST client (orders, refunds, payment lookups) with timeouts and retries on safe calls.
    Built on ``requests`` so there is no heavy SDK (the official one needs ``pkg_resources``, missing on modern Python)."""

    BASE = "https://api.razorpay.com/v1"

    def __init__(self, key_id, key_secret):
        self.session = requests.Session()
        self.session.auth = (key_id, key_secret)
        self.session.mount("https://", requests.adapters.HTTPAdapter(max_retries=requests.adapters.Retry(
            total=2, backoff_factor=0.4, status_forcelist=(502, 503, 504), allowed_methods=frozenset({"GET"}))))
        api = self

        class _Orders:
            @staticmethod
            def create(data):
                return api._call("POST", "/orders", json=data)

            @staticmethod
            def payments(order_id):
                return api._call("GET", f"/orders/{order_id}/payments")

        class _Payments:
            @staticmethod
            def refund(payment_id, data):
                return api._call("POST", f"/payments/{payment_id}/refund", json=data)

        self.order, self.payment = _Orders, _Payments

    def _call(self, method, path, **kw):
        r = self.session.request(method, self.BASE + path, timeout=PROVIDER_TIMEOUT, **kw)
        r.raise_for_status()
        return r.json()



class RazorpayGateway(BaseGateway):
    name = "razorpay"
    signature_header = "X-Razorpay-Signature"
    SCRIPT_URL = "https://checkout.razorpay.com/v1/checkout.js"

    @classmethod
    def is_configured(cls):
        return bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET and settings.RAZORPAY_WEBHOOK_SECRET)

    def _client(self):
        return RazorpayAPI(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)

    def create_checkout(self, *, amount, currency, bill, restaurant_name, idempotency_key, customer, payment_id=None):
        try:
            order = self._client().order.create({"amount": to_minor(amount, currency), "currency": currency.upper(),
                                                 "receipt": bill.bill_number[:40], "notes": {"bill": bill.bill_number}})
        except Exception as exc:
            raise DomainError("The payment provider could not start checkout. Please try again.", "provider_error") from exc
        return Checkout(reference=order["id"], data={
            "sdk": "razorpay", "script_url": self.SCRIPT_URL,
            "options": {"key": settings.RAZORPAY_KEY_ID, "order_id": order["id"], "amount": order["amount"], "currency": order["currency"],
                        "name": "Fodee", "description": f"Bill {bill.bill_number} at {restaurant_name}"[:255],
                        "prefill": {"email": customer.email}},
        })  # only public checkout data: the key id, never the secret

    def verify_signature(self, raw_body, signature):
        expected = hmac.new(settings.RAZORPAY_WEBHOOK_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
        return bool(signature) and hmac.compare_digest(expected, signature)

    def parse_event(self, raw_body, headers=None):
        ev = json.loads(raw_body)
        kind = ev["event"]
        event_id = (headers or {}).get("X-Razorpay-Event-Id") or hashlib.sha256(raw_body).hexdigest()
        pay = ev.get("payload", {}).get("payment", {}).get("entity")
        ref = ev.get("payload", {}).get("refund", {}).get("entity")
        if kind == "payment.captured" and pay:
            return {"event_id": event_id, "type": "payment.succeeded", "reference": pay["order_id"], "payment_ref": pay["id"],
                    "amount": str(from_minor(pay["amount"], pay["currency"])), "currency": pay["currency"]}
        if kind == "payment.failed" and pay:
            return {"event_id": event_id, "type": "payment.failed", "reference": pay["order_id"], "payment_ref": pay["id"],
                    "reason": (pay.get("error_description") or "Payment failed")[:255]}
        if kind in ("refund.created", "refund.processed", "refund.failed") and ref:
            state = {"refund.processed": "refund.succeeded", "refund.failed": "refund.failed"}.get(kind)
            if not state:
                return None  # created = still pending; processed/failed decide
            return {"event_id": event_id, "type": state, "payment_ref": ref["payment_id"], "refund_ref": ref["id"],
                    "amount": str(from_minor(ref["amount"], ref.get("currency", "INR"))), "currency": ref.get("currency", "INR")}
        return None

    def fetch_status(self, payment):
        try:
            items = self._client().order.payments(payment.provider_reference).get("items", [])
        except Exception:
            return None
        for p in items:
            if p.get("status") == "captured":
                return {"event_id": f"poll-{payment.provider_reference}", "type": "payment.succeeded", "reference": payment.provider_reference,
                        "payment_ref": p["id"], "amount": str(from_minor(p["amount"], p["currency"])), "currency": p["currency"]}
        return None  # failed attempts can be retried inside the same Razorpay order, so only expiry (by age) ends it

    def refund(self, payment, amount, idempotency_key):
        if not payment.provider_payment_id:
            raise DomainError("This payment cannot be refunded yet: the provider has not confirmed its payment id.", "not_refundable")
        try:
            r = self._client().payment.refund(payment.provider_payment_id, {"amount": to_minor(amount, payment.currency), "speed": "normal",
                                                                          "receipt": f"refund-{idempotency_key}"[:40]})
        except Exception as exc:
            raise DomainError("The payment provider could not process the refund. Try again later.", "provider_error") from exc
        return r["id"], "succeeded" if r.get("status") == "processed" else "pending"


GATEWAYS = {"mock": MockGateway, "stripe": StripeGateway, "razorpay": RazorpayGateway}


def get_gateway(provider: str) -> BaseGateway:
    cls = GATEWAYS.get(provider)
    if cls is None or not cls.is_configured():
        raise DomainError(f"Payment provider '{provider}' is not configured.", "provider_unavailable")
    return cls()
