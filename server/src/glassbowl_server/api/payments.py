"""Payment routes: an owner's checkout, and the webhook Stripe calls."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel

from glassbowl_server.api.deps import ClockDep, EventServiceDep, SettingsDep
from glassbowl_server.db import SessionDep
from glassbowl_server.integrations.payments import PaymentGateway, verify_webhook
from glassbowl_server.services.payments import CheckoutService, PaymentWebhooks

router = APIRouter(tags=["payments"])

WEBHOOK_PATH = "/stripe/webhook"


def get_payment_gateway(request: Request) -> PaymentGateway:
    gateway: PaymentGateway = request.app.state.payment_gateway
    return gateway


PaymentGatewayDep = Annotated[PaymentGateway, Depends(get_payment_gateway)]


def get_checkout_service(
    session: SessionDep,
    events: EventServiceDep,
    gateway: PaymentGatewayDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> CheckoutService:
    return CheckoutService(session, events, gateway, settings.app.url, clock)


class CheckoutIn(BaseModel):
    step: Literal["details", "check", "rounds", "lock"] = "check"
    """The setup step Stripe sends the organiser back to."""


class CheckoutOut(BaseModel):
    url: str
    """Stripe's hosted payment page: the app sends the browser there."""


@router.post("/events/{event_id}/checkout")
async def start_checkout(
    event_id: uuid.UUID,
    service: Annotated[CheckoutService, Depends(get_checkout_service)],
    body: CheckoutIn | None = None,
) -> CheckoutOut:
    step = (body or CheckoutIn()).step
    return CheckoutOut(url=await service.start(event_id, step))


class ReceivedOut(BaseModel):
    received: bool = True


def get_payment_webhooks(
    session: SessionDep, clock: ClockDep, gateway: PaymentGatewayDep
) -> PaymentWebhooks:
    return PaymentWebhooks(session, clock, gateway)


@router.post(WEBHOOK_PATH)
async def stripe_webhook(
    request: Request,
    settings: SettingsDep,
    webhooks: Annotated[PaymentWebhooks, Depends(get_payment_webhooks)],
    stripe_signature: Annotated[str | None, Header()] = None,
) -> ReceivedOut:
    """Signed by Stripe, checked against the raw body before anything is parsed. Answers 200
    for events it ignores too, so Stripe doesn't retry them."""
    secret = settings.stripe.webhook_secret
    event = verify_webhook(
        await request.body(), stripe_signature, secret.get_secret_value() if secret else None
    )
    await webhooks.handle(event)
    return ReceivedOut()
