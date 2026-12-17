"""Polar webhook deliveries for tests, signed as Polar signs them (Standard Webhooks): the base64
HMAC-SHA256 of ``{webhook-id}.{timestamp}.{raw body}``, sent as ``webhook-signature: v1,…``.

The orders and disputes carry every field Polar's SDK requires, so they load as real ones do;
the made-up customer is there to show none of it reaches the audit log.
"""

import base64
import hashlib
import hmac
import itertools
import json
import time
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

WEBHOOK_SECRET = "whsec_test_glassbowl"
WEBHOOK = "/polar/webhook"
PASS_PRICE = 900

_ids = itertools.count(1)
_AT = "2027-04-01T09:00:00Z"


def signed_headers(
    body: bytes, delivery_id: str, secret: str = WEBHOOK_SECRET, at: int | None = None
) -> dict[str, str]:
    timestamp = str(int(time.time()) if at is None else at)
    signed = f"{delivery_id}.{timestamp}.".encode() + body
    mac = hmac.new(secret.encode(), signed, hashlib.sha256).digest()
    return {
        "webhook-id": delivery_id,
        "webhook-timestamp": timestamp,
        "webhook-signature": f"v1,{base64.b64encode(mac).decode()}",
    }


def event_body(type_: str, data: dict[str, Any]) -> bytes:
    payload = {"type": type_, "timestamp": _AT, "api_version": "2026-10", "data": data}
    return json.dumps(payload).encode()


def post(client: TestClient, body: bytes, headers: dict[str, str] | None) -> Response:
    """Posted as Polar posts it, without the client header. Use a signed-out client."""
    sent = {"Content-Type": "application/json", **(headers or {})}
    # Blank the test client's default client header: Polar doesn't send one.
    sent["X-Glassbowl-Client"] = ""
    return client.request("POST", WEBHOOK, content=body, headers=sent)


def deliver(
    client: TestClient, type_: str, data: dict[str, Any], delivery_id: str | None = None
) -> Response:
    body = event_body(type_, data)
    return post(client, body, signed_headers(body, delivery_id or f"msg_{next(_ids)}"))


def order(
    event_id: str,
    order_id: str = "order-1",
    *,
    status: str = "paid",
    refunded: int = 0,
    total: int = PASS_PRICE,
    metadata: dict[str, Any] | None = None,
    checkout_id: str | None = None,
) -> dict[str, Any]:
    """An order from an Event Pass checkout as ``PolarGateway`` creates it. ``refunded`` is split
    into amount and tax the way ``total`` is: a tenth of it is tax."""
    tax, refunded_tax = total // 10, refunded // 10
    return {
        "id": order_id,
        "created_at": _AT,
        "modified_at": None,
        "status": status,
        "paid": True,
        "subtotal_amount": total - tax,
        "discount_amount": 0,
        "net_amount": total - tax,
        "tax_amount": tax,
        "total_amount": total,
        "applied_balance_amount": 0,
        "due_amount": 0,
        "refunded_amount": refunded - refunded_tax,
        "refunded_tax_amount": refunded_tax,
        "currency": "usd",
        "billing_reason": "purchase",
        "billing_name": "Ada Lovelace",
        "billing_address": None,
        "invoice_number": None,
        "is_invoice_generated": False,
        "receipt_number": None,
        "units": None,
        "customer_id": "customer-1",
        "product_id": "product-pass",
        "discount_id": None,
        "subscription_id": None,
        "checkout_id": checkout_id or f"checkout-of-{order_id}",
        "metadata": {"event_id": event_id, "plan": "PASS"} if metadata is None else metadata,
        "platform_fee_amount": 0,
        "platform_fee_currency": None,
        "customer": _customer(),
        "product": None,
        "discount": None,
        "subscription": None,
        "items": [],
        "description": "Event Pass",
        "refundable_amount": total - tax - (refunded - refunded_tax),
        "refundable_tax_amount": tax - refunded_tax,
    }


def dispute(order_id: str, amount: int = PASS_PRICE) -> dict[str, Any]:
    tax = amount // 10
    return {
        "created_at": _AT,
        "modified_at": None,
        "id": "dispute-1",
        "status": "needs_response",
        "resolved": False,
        "closed": False,
        "amount": amount - tax,
        "tax_amount": tax,
        "currency": "usd",
        "reason": "fraudulent",
        "evidence_due_by": None,
        "past_due": False,
        "order_id": order_id,
        "payment_id": "payment-1",
        "customer": _customer(),
        "case_id": None,
    }


def _customer() -> dict[str, Any]:
    return {
        "id": "customer-1",
        "created_at": _AT,
        "modified_at": None,
        "metadata": {},
        "email": "buyer@example.com",
        "email_verified": True,
        "type": "individual",
        "name": "Ada Lovelace",
        "billing_name": "Ada Lovelace",
        "billing_address": None,
        "tax_id": None,
        "organization_id": "organization-1",
        "deleted_at": None,
        "first_user_event_at": None,
        "avatar_url": None,
    }


def pay(client: TestClient, event_id: str, order_id: str = "order-1", **kw: Any) -> Response:
    return deliver(client, "order.paid", order(event_id, order_id, **kw))


def refund(client: TestClient, event_id: str, order_id: str, refunded: int, **kw: Any) -> Response:
    status = "refunded" if refunded >= kw.get("total", PASS_PRICE) else "partially_refunded"
    data = order(event_id, order_id, status=status, refunded=refunded, **kw)
    return deliver(client, "order.refunded", data)


def checkout(
    checkout_id: str = "checkout-1", *, status: str = "open", expires_at: str = _AT
) -> dict[str, Any]:
    """A checkout session as Polar's API answers for one, with every field the SDK requires."""
    return {
        "id": checkout_id,
        "created_at": _AT,
        "modified_at": None,
        "payment_processor": "stripe",
        "status": status,
        "client_secret": "secret",
        "url": f"https://sandbox.polar.sh/checkout/{checkout_id}",
        "expires_at": expires_at,
        "success_url": "https://app/done",
        "return_url": None,
        "embed_origin": None,
        "amount": PASS_PRICE,
        "units": None,
        "min_units": None,
        "max_units": None,
        "discount_amount": 0,
        "net_amount": PASS_PRICE,
        "tax_amount": None,
        "tax_behavior": None,
        "total_amount": PASS_PRICE,
        "currency": "usd",
        "allow_trial": None,
        "active_trial_interval": None,
        "active_trial_interval_count": None,
        "trial_end": None,
        "organization_id": "organization-1",
        "product_id": "product-pass",
        "product_price_id": None,
        "discount_id": None,
        "allow_discount_codes": True,
        "require_billing_address": False,
        "is_discount_applicable": False,
        "is_free_product_price": False,
        "is_payment_required": True,
        "is_payment_setup_required": False,
        "is_payment_form_required": True,
        "customer_id": None,
        "is_business_customer": False,
        "customer_name": None,
        "customer_email": None,
        "customer_ip_address": None,
        "customer_billing_name": None,
        "customer_billing_address": None,
        "customer_tax_id": None,
        "payment_method_type": None,
        "payment_processor_metadata": {},
        "billing_address_fields": {
            field: "optional"
            for field in ("country", "state", "city", "postal_code", "line1", "line2")
        },
        "trial_interval": None,
        "trial_interval_count": None,
        "metadata": {},
        "external_customer_id": None,
        "products": [],
        "product": None,
        "product_price": None,
        "prices": None,
        "discount": None,
        "subscription_id": None,
        "attached_custom_fields": None,
        "customer_metadata": {},
    }
