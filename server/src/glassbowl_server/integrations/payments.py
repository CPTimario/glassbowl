"""Stripe: creating Checkout Sessions for the Event Pass, and checking webhook signatures.

Card details never reach Glassbowl: the organiser pays on Stripe's hosted page, and Stripe tells
the webhook (``services/payments.py``) when the payment went through.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import stripe

from glassbowl_server.errors import InvalidWebhookError, PaymentsUnavailableError
from glassbowl_server.models import Plan

logger = logging.getLogger(__name__)

_NO_PAGE = "the payment page couldn't be opened; try again"


@dataclass(frozen=True)
class CheckoutRequest:
    event_id: uuid.UUID
    success_url: str
    cancel_url: str
    expires_at: datetime
    """When Stripe stops taking payment on the session: at least 30 minutes ahead."""


@dataclass(frozen=True)
class Checkout:
    session_id: str
    url: str
    """Stripe's hosted payment page, to send the organiser to."""


class PaymentGateway(Protocol):
    async def create_checkout(self, request: CheckoutRequest) -> Checkout:
        """Create a Checkout Session for the Event Pass."""
        ...

    async def is_event_pass(self, payment_intent: str) -> bool:
        """Whether the PaymentIntent was made by one of our Event Pass checkouts (its metadata
        carries the event's ID and ``plan: PASS``), for a refund or dispute that arrives before
        its payment."""
        ...


class StripeGateway:
    def __init__(self, api_key: str, price: str) -> None:
        self.client = stripe.StripeClient(api_key, max_network_retries=2)
        self.price = price

    async def create_checkout(self, request: CheckoutRequest) -> Checkout:
        event_id = str(request.event_id)
        params: Any = {
            "mode": "payment",
            "line_items": [{"price": self.price, "quantity": 1}],
            "client_reference_id": event_id,
            "metadata": {"event_id": event_id, "plan": Plan.PASS.value},
            # Charges, refunds and disputes then carry the event too, in Stripe's dashboard.
            "payment_intent_data": {"metadata": {"event_id": event_id, "plan": Plan.PASS.value}},
            "success_url": request.success_url,
            "cancel_url": request.cancel_url,
            "expires_at": int(request.expires_at.timestamp()),
        }
        try:
            # One call per upgrade: the SDK's sync client in a thread, so no async HTTP library.
            session = await asyncio.to_thread(self.client.v1.checkout.sessions.create, params)
        except stripe.StripeError as error:
            logger.error("Stripe refused the Checkout Session: %s", error)
            raise PaymentsUnavailableError(_NO_PAGE) from error
        if not session.url:
            raise PaymentsUnavailableError(_NO_PAGE)
        return Checkout(session.id, session.url)

    async def is_event_pass(self, payment_intent: str) -> bool:
        try:
            found = await asyncio.to_thread(self.client.v1.payment_intents.retrieve, payment_intent)
        except stripe.InvalidRequestError:
            return False  # not on this account
        except stripe.StripeError as error:
            raise PaymentsUnavailableError("Stripe couldn't be reached") from error
        # The plan marker too: a custom plan's invoice may carry the event's ID as well.
        metadata = found.metadata
        if not metadata or "event_id" not in metadata or "plan" not in metadata:
            return False
        return bool(metadata["plan"] == Plan.PASS.value)


class NoGateway:
    """For a server without Stripe settings, such as local development."""

    async def create_checkout(self, request: CheckoutRequest) -> Checkout:
        raise PaymentsUnavailableError("payments aren't set up on this server")

    async def is_event_pass(self, payment_intent: str) -> bool:
        raise PaymentsUnavailableError("payments aren't set up on this server")


def verify_webhook(payload: bytes, signature: str | None, secret: str | None) -> dict[str, Any]:
    """The Stripe event in ``payload``, if ``signature`` (the ``Stripe-Signature`` header) signs
    these exact bytes with ``secret`` and is under five minutes old, which stops replays of old
    deliveries. Raises ``InvalidWebhookError`` otherwise."""
    if not secret:
        raise PaymentsUnavailableError("payments aren't set up on this server")
    if not signature:
        raise InvalidWebhookError("the delivery isn't signed")
    try:
        event = stripe.Webhook.construct_event(payload, signature, secret)
    except stripe.SignatureVerificationError as error:
        raise InvalidWebhookError("the delivery's signature doesn't match") from error
    except ValueError as error:
        raise InvalidWebhookError("the delivery isn't a Stripe event") from error
    data: dict[str, Any] = event.to_dict()
    return data
