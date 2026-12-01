"""Provider-hosted payment flows; Fodee never receives raw card or bank credentials."""
import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from urllib.parse import urlparse

from django.conf import settings

from common.exceptions import DomainError


@dataclass
class GatewayIntent:
    reference: str
    checkout_url: str = ""
    checkout_data: dict = field(default_factory=dict)


@dataclass
class GatewayRefund:
    reference: str
    status: str


def _minor_units(amount, currency):
    if currency not in {"USD", "INR"}:
        raise DomainError(f"Currency '{currency}' is not supported by this payment provider.", "unsupported_currency")
    minor = Decimal(str(amount)) * 100
    if minor != minor.to_integral_value():
        raise DomainError("Payment amount must have no more than two decimal places.", "bad_amount")
    return int(minor)


def _provider_minor_units(amount, currency, provider, supported_currency):
    if currency != supported_currency:
        raise DomainError(
            f"{provider} checkout requires {supported_currency} currency.",
            "unsupported_currency",
        )
    return _minor_units(amount, currency)


def _stripe_value(resource, name, default=None):
    if isinstance(resource, dict):
        return resource.get(name, default)
    return getattr(resource, name, default)


class BaseGateway:
    name = "base"

    def create_intent(self, amount, currency, metadata=None, idempotency_key="") -> GatewayIntent:
        raise NotImplementedError

    def parse_webhook(self, raw_body: bytes, signature: str, event_id="") -> dict:
        raise NotImplementedError

    def refund(self, provider_reference, provider_payment_reference, amount, currency, idempotency_key) -> GatewayRefund:
        raise NotImplementedError


class MockGateway(BaseGateway):
    name = "mock"

    def create_intent(self, amount, currency, metadata=None, idempotency_key=""):
        return GatewayIntent(reference=f"mock_pi_{uuid.uuid4().hex}")

    @staticmethod
    def sign(raw_body: bytes, secret=None) -> str:
        secret = secret or settings.PAYMENT_WEBHOOK_SECRETS["mock"]
        return hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()

    def parse_webhook(self, raw_body, signature, event_id=""):
        expected = self.sign(raw_body)
        if not signature or not hmac.compare_digest(expected, signature):
            raise DomainError("Invalid webhook signature.", "bad_signature")
        try:
            payload = json.loads(raw_body)
            return {
                **payload,
                "event_id": payload["event_id"],
                "event_type": payload["type"],
                "provider_reference": payload["provider_reference"],
                "provider_payment_reference": "",
                "refund_reference": "",
            }
        except (ValueError, KeyError, TypeError):
            raise DomainError("Malformed webhook payload.", "bad_payload") from None

    def refund(self, provider_reference, provider_payment_reference, amount, currency, idempotency_key):
        digest = hashlib.sha256(idempotency_key.encode()).hexdigest()[:32]
        return GatewayRefund(reference=f"mock_re_{digest}", status="succeeded")


class StripeGateway(BaseGateway):
    name = "stripe"

    def _client(self):
        if not settings.STRIPE_SECRET_KEY or not settings.STRIPE_WEBHOOK_SECRET:
            raise DomainError("Stripe is not fully configured.", "provider_unavailable")
        import stripe

        stripe.api_key = settings.STRIPE_SECRET_KEY
        return stripe

    def create_intent(self, amount, currency, metadata=None, idempotency_key=""):
        stripe = self._client()
        frontend_url = urlparse(settings.FRONTEND_URL)
        if not frontend_url.netloc or (not settings.DEBUG and frontend_url.scheme != "https"):
            raise DomainError("Set FRONTEND_URL to the customer-facing HTTPS site before enabling Stripe.", "provider_unavailable")
        details = metadata or {}
        session_metadata = {
            "payment_id": str(details["payment_id"]),
            "bill_number": str(details.get("bill_number", "")),
        }
        session_options = {
            "mode": "payment",
            "line_items": [{
                "price_data": {
                    "currency": currency.lower(),
                    "unit_amount": _provider_minor_units(amount, currency, "Stripe", "USD"),
                    "product_data": {"name": f"Fodee bill {session_metadata['bill_number']}"},
                },
                "quantity": 1,
            }],
            "metadata": session_metadata,
            "payment_intent_data": {"metadata": session_metadata},
            "success_url": f"{settings.FRONTEND_URL.rstrip('/')}/payment/success?payment={session_metadata['payment_id']}",
            "cancel_url": f"{settings.FRONTEND_URL.rstrip('/')}/payment/success?payment={session_metadata['payment_id']}&cancelled=1",
        }
        if settings.STRIPE_PAYMENT_METHOD_TYPES:
            session_options["payment_method_types"] = settings.STRIPE_PAYMENT_METHOD_TYPES
        try:
            session = stripe.checkout.Session.create(
                **session_options,
                idempotency_key=idempotency_key,
            )
        except stripe.StripeError as exc:
            raise DomainError("Stripe could not start checkout. Try again.", "provider_error") from exc
        return GatewayIntent(
            reference=_stripe_value(session, "id", ""),
            checkout_url=_stripe_value(session, "url", "") or "",
        )

    def parse_webhook(self, raw_body, signature, event_id=""):
        stripe = self._client()
        try:
            event = stripe.Webhook.construct_event(raw_body, signature, settings.STRIPE_WEBHOOK_SECRET)
        except (ValueError, stripe.error.SignatureVerificationError):
            raise DomainError("Invalid Stripe webhook signature or payload.", "bad_signature") from None
        event_type = event["type"]
        session = event["data"]["object"]
        outcome = "ignored"
        if event_type in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
            outcome = "payment.succeeded" if _stripe_value(session, "payment_status") == "paid" else "payment.pending"
        elif event_type in {"checkout.session.async_payment_failed", "checkout.session.expired"}:
            outcome = "payment.failed"
        elif event_type in {"refund.created", "refund.updated"}:
            status = _stripe_value(event["data"]["object"], "status")
            outcome = {
                "succeeded": "refund.succeeded",
                "failed": "refund.failed",
            }.get(status, "refund.pending")
            refund = event["data"]["object"]
            payment_intent = _stripe_value(refund, "payment_intent", "")
            return {
                "event_id": event["id"],
                "event_type": outcome,
                "provider_reference": "",
                "provider_payment_reference": _stripe_value(payment_intent, "id", payment_intent) or "",
                "refund_reference": _stripe_value(refund, "id", ""),
                "amount": str(Decimal(_stripe_value(refund, "amount", -1)) / 100),
                "currency": (_stripe_value(refund, "currency", "") or "").upper(),
                "reason": "",
            }
        amount = _stripe_value(session, "amount_total")
        payment_intent = _stripe_value(session, "payment_intent", "")
        return {
            "event_id": event["id"],
            "event_type": outcome,
            "provider_reference": _stripe_value(session, "id", ""),
            "provider_payment_reference": _stripe_value(payment_intent, "id", payment_intent) or "",
            "refund_reference": "",
            "amount": str(Decimal(amount) / 100) if amount is not None else "-1",
            "currency": (_stripe_value(session, "currency", "") or "").upper(),
            "reason": "Stripe reported checkout failure" if outcome == "payment.failed" else "",
        }

    def refund(self, provider_reference, provider_payment_reference, amount, currency, idempotency_key):
        if not provider_payment_reference:
            raise DomainError("Stripe has not provided a refundable payment reference yet.", "not_refundable")
        stripe = self._client()
        try:
            refund = stripe.Refund.create(
                payment_intent=provider_payment_reference,
                amount=_provider_minor_units(amount, currency, "Stripe", "USD"),
                idempotency_key=idempotency_key,
            )
        except stripe.StripeError as exc:
            raise DomainError("Stripe could not process the refund.", "provider_error") from exc
        status = "succeeded" if refund.status == "succeeded" else "failed" if refund.status == "failed" else "pending"
        return GatewayRefund(reference=refund.id, status=status)


class RazorpayGateway(BaseGateway):
    name = "razorpay"

    def _client(self):
        if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET or not settings.RAZORPAY_WEBHOOK_SECRET:
            raise DomainError("Razorpay is not fully configured.", "provider_unavailable")
        import razorpay

        return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))

    def create_intent(self, amount, currency, metadata=None, idempotency_key=""):
        details = metadata or {}
        client = self._client()
        from razorpay.errors import BadRequestError, GatewayError, ServerError

        try:
            order = client.order.create({
                "amount": _provider_minor_units(amount, currency, "Razorpay", "INR"),
                "currency": currency,
                "receipt": f"fodee-{str(details['payment_id'])[:32]}",
                "payment_capture": 1,
                "notes": {
                    "payment_id": str(details["payment_id"]),
                    "bill_number": str(details.get("bill_number", "")),
                },
            }, headers={"X-Idempotency-Key": idempotency_key})
        except (BadRequestError, GatewayError, ServerError) as exc:
            raise DomainError("Razorpay could not start checkout. Try again.", "provider_error") from exc
        checkout_data = {
            "key": settings.RAZORPAY_KEY_ID,
            "order_id": order["id"],
            "amount": order["amount"],
            "currency": order["currency"],
            "name": "Fodee",
            "description": f"Bill {details.get('bill_number', '')}",
            "prefill": {"name": details.get("customer_name", ""), "email": details.get("customer_email", "")},
        }
        return GatewayIntent(reference=order["id"], checkout_data=checkout_data)

    def parse_webhook(self, raw_body, signature, event_id=""):
        expected = hmac.new(
            settings.RAZORPAY_WEBHOOK_SECRET.encode(), raw_body, hashlib.sha256,
        ).hexdigest()
        if not signature or not hmac.compare_digest(expected, signature):
            raise DomainError("Invalid Razorpay webhook signature.", "bad_signature")
        try:
            payload = json.loads(raw_body)
            event_type = payload["event"]
        except (ValueError, KeyError, TypeError):
            raise DomainError("Malformed Razorpay webhook payload.", "bad_payload") from None
        if event_type.startswith("payment."):
            try:
                entity = payload["payload"]["payment"]["entity"]
                order_id = entity.get("order_id", "")
                payment_reference = entity.get("id", "")
                amount = entity["amount"]
                currency = entity["currency"]
                refund_reference = ""
            except (ValueError, KeyError, TypeError):
                raise DomainError("Malformed Razorpay webhook payload.", "bad_payload") from None
        elif event_type.startswith("refund."):
            try:
                entity = payload["payload"]["refund"]["entity"]
                payment_reference = entity["payment_id"]
                amount = entity["amount"]
                currency = "INR"
                refund_reference = entity["id"]
                order_id = ""
            except (ValueError, KeyError, TypeError):
                raise DomainError("Malformed Razorpay webhook payload.", "bad_payload") from None
        else:
            return {
                "event_id": event_id or payload.get("id", ""),
                "event_type": "ignored",
                "provider_reference": "",
                "provider_payment_reference": "",
                "refund_reference": "",
                "amount": "-1",
                "currency": "",
                "reason": "",
            }
        normalized_type = {
            "payment.captured": "payment.succeeded",
            "payment.failed": "payment.failed",
            "refund.processed": "refund.succeeded",
            "refund.failed": "refund.failed",
            "refund.created": "refund.pending",
        }.get(event_type, "ignored")
        return {
            "event_id": event_id or payload.get("id", ""),
            "event_type": normalized_type,
            "provider_reference": order_id or "",
            "provider_payment_reference": payment_reference,
            "refund_reference": refund_reference,
            "amount": str(Decimal(amount) / 100),
            "currency": currency.upper(),
            "reason": entity.get("error_description", "Razorpay reported payment failure"),
        }

    def refund(self, provider_reference, provider_payment_reference, amount, currency, idempotency_key):
        if not provider_payment_reference:
            raise DomainError("Razorpay has not provided a refundable payment reference yet.", "not_refundable")
        client = self._client()
        from razorpay.errors import BadRequestError, GatewayError, ServerError

        try:
            refund = client.payment.refund(
                provider_payment_reference,
                {"amount": _provider_minor_units(amount, currency, "Razorpay", "INR"), "notes": {"fodee_refund_key": idempotency_key}},
                headers={"X-Idempotency-Key": idempotency_key},
            )
        except (BadRequestError, GatewayError, ServerError) as exc:
            raise DomainError("Razorpay could not process the refund.", "provider_error") from exc
        status = "succeeded" if refund.get("status") in {"processed", "succeeded", "completed"} else "failed" if refund.get("status") == "failed" else "pending"
        return GatewayRefund(reference=refund["id"], status=status)


GATEWAYS = {"mock": MockGateway, "stripe": StripeGateway, "razorpay": RazorpayGateway}


def get_gateway(provider: str) -> BaseGateway:
    try:
        return GATEWAYS[provider]()
    except KeyError:
        raise DomainError(f"Payment provider '{provider}' is not configured.", "provider_unavailable") from None
