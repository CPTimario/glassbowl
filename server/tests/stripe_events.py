"""Stripe webhook deliveries for tests, signed the way Stripe signs them: an HMAC-SHA256 over
``{timestamp}.{raw body}`` with the endpoint's secret, sent as ``Stripe-Signature``."""

import hashlib
import hmac
import itertools
import json
import time
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

WEBHOOK_SECRET = "whsec_test_glassbowl"
WEBHOOK = "/stripe/webhook"
PASS_PRICE = 900

_ids = itertools.count(1)


def signature(body: bytes, secret: str = WEBHOOK_SECRET, at: int | None = None) -> str:
    timestamp = int(time.time()) if at is None else at
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"


def event_body(type_: str, data: dict[str, Any], event_id: str | None = None) -> bytes:
    event = {
        "id": event_id or f"evt_test_{next(_ids)}",
        "object": "event",
        "type": type_,
        "data": {"object": data},
    }
    return json.dumps(event).encode()


def post(client: TestClient, body: bytes, signature_header: str | None) -> Response:
    """Posted as Stripe posts it, without the client header. Use a signed-out client."""
    headers = {"Content-Type": "application/json"}
    if signature_header is not None:
        headers["Stripe-Signature"] = signature_header
    # Blank the test client's default client header: Stripe doesn't send one.
    headers["X-Glassbowl-Client"] = ""
    return client.request("POST", WEBHOOK, content=body, headers=headers)


def deliver(
    client: TestClient, type_: str, data: dict[str, Any], event_id: str | None = None
) -> Response:
    body = event_body(type_, data, event_id)
    return post(client, body, signature(body))


def checkout_session(
    event_id: str,
    session_id: str = "cs_test_1",
    *,
    payment_status: str = "paid",
    payment_intent: str = "pi_test_1",
    amount: int = PASS_PRICE,
) -> dict[str, Any]:
    """A Checkout Session object as ``StripeGateway`` creates it, after payment."""
    return {
        "id": session_id,
        "object": "checkout.session",
        "mode": "payment",
        "payment_status": payment_status,
        "client_reference_id": event_id,
        "metadata": {"event_id": event_id, "plan": "PASS"},
        "amount_total": amount,
        "currency": "usd",
        "payment_intent": payment_intent,
        "customer_details": {"email": "buyer@example.com", "name": "Ada Lovelace"},
    }


def pay(client: TestClient, event_id: str, session_id: str = "cs_test_1", **kw: Any) -> Response:
    payment_intent = kw.pop("payment_intent", f"pi_{session_id}")
    data = checkout_session(event_id, session_id, payment_intent=payment_intent, **kw)
    return deliver(client, "checkout.session.completed", data)


def charge_refunded(payment_intent: str, refunded: int, amount: int = PASS_PRICE) -> dict[str, Any]:
    return {
        "id": "ch_test_1",
        "object": "charge",
        "payment_intent": payment_intent,
        "amount": amount,
        "amount_refunded": refunded,
        "refunded": refunded == amount,
        "currency": "usd",
        "billing_details": {"name": "Ada Lovelace"},
    }


def dispute(payment_intent: str, amount: int = PASS_PRICE) -> dict[str, Any]:
    return {
        "id": "dp_test_1",
        "object": "dispute",
        "payment_intent": payment_intent,
        "charge": "ch_test_1",
        "amount": amount,
        "currency": "usd",
        "reason": "fraudulent",
    }
