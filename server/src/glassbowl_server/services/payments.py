"""Buying an Event Pass: the checkout an owner starts, and the webhook Stripe calls when money
moves.

The webhook is idempotent twice over: each Stripe event is handled once (``stripe_events``), and
each Checkout Session is recorded once (``payments``), since a session can be reported by both
``checkout.session.completed`` and ``checkout.session.async_payment_succeeded``. Its effects and
the "handled" mark commit together, so a failure leaves the event for Stripe's retry.

What reaches the public audit log: ``payment.received``, ``payment.refunded`` and
``payment.disputed``, with the pass, the amount and the currency only, never card or billing
details.
"""

import logging
import uuid
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_draw.canonical import CanonicalValue
from glassbowl_server.clock import Clock
from glassbowl_server.errors import ConflictError, InvalidWebhookError, PaymentNotRecordedError
from glassbowl_server.integrations.payments import CheckoutRequest, PaymentGateway
from glassbowl_server.models import Event, Payment, Plan
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.repositories.entries import EntryRepository
from glassbowl_server.repositories.event_rows import lock_event, lock_event_if_exists
from glassbowl_server.repositories.payments import PaymentRepository
from glassbowl_server.rules import plans
from glassbowl_server.services.events import EventService
from glassbowl_server.services.permissions import Action
from glassbowl_server.services.plans import PlanService

logger = logging.getLogger(__name__)


CHECKOUT_LIFETIME = timedelta(minutes=30)
"""How long a Checkout Session takes payment: Stripe's shortest, so an abandoned one soon stops
standing in for a new one."""
REUSE_MARGIN = timedelta(minutes=5)
"""An open session closer than this to expiring isn't handed out again."""


class CheckoutService:
    def __init__(
        self,
        session: AsyncSession,
        events: EventService,
        gateway: PaymentGateway,
        app_url: str,
        clock: Clock,
    ) -> None:
        self.session = session
        self.events = events
        self.gateway = gateway
        self.app_url = app_url
        self.clock = clock

    async def start(self, event_id: uuid.UUID, step: str = "check") -> str:
        """The URL of Stripe's payment page for this event's Event Pass. Owners only, before the
        list is locked in, and only while the pass would cover the list: over that, the error
        says to contact us. While an earlier session can still be paid (another tab, a
        reload), it's that one again, so the pass isn't paid for twice. Stripe sends the organiser
        back to the setup ``step`` they bought it from."""
        await self.events.authorize(event_id, Action.BUY_PASS)
        payments = PaymentRepository(self.session)
        # Locked so two tabs take turns: the second finds the first's session.
        event = await lock_event(self.session, event_id)
        if event.frozen_at is not None:
            raise ConflictError("the list is locked in: the event's plan can't change any more")
        if event.plan != Plan.FREE:
            raise ConflictError("this event already has a paid plan")
        plans.check_pass_covers(await EntryRepository(self.session, event_id).count())
        now = self.clock()
        open_ = await payments.open_checkout(event_id)
        if open_ is not None and open_.expires_at > now + REUSE_MARGIN:
            return open_.url
        back = f"{self.app_url}/events/{event_id}/setup/{step}"
        request = CheckoutRequest(
            event_id=event_id,
            success_url=f"{back}?checkout=done",
            cancel_url=f"{back}?checkout=cancelled",
            expires_at=now + CHECKOUT_LIFETIME,
        )
        checkout = await self.gateway.create_checkout(request)
        await payments.keep_open_checkout(event_id, checkout, request.expires_at)
        await self.session.commit()
        return checkout.url


class _Session(BaseModel):
    """The fields of a Checkout Session the webhook reads; Stripe sends many more."""

    id: str
    payment_status: str
    client_reference_id: str | None = None
    metadata: dict[str, str] = {}
    amount_total: int | None = None
    currency: str | None = None
    payment_intent: str | None = None


class _Charge(BaseModel):
    payment_intent: str | None = None
    amount_refunded: int
    currency: str


class _Dispute(BaseModel):
    payment_intent: str | None = None
    amount: int
    currency: str


class PaymentWebhooks:
    def __init__(self, session: AsyncSession, clock: Clock, gateway: PaymentGateway) -> None:
        self.session = session
        self.clock = clock
        self.gateway = gateway
        self.payments = PaymentRepository(session)

    async def handle(self, event: dict[str, Any]) -> None:
        """Act on one verified Stripe event. Types it doesn't handle are ignored.

        Not followed yet: ``refund.failed`` (a refund that bounces after ``charge.refunded``
        stays logged, and the event stays on Free) and ``charge.dispute.closed`` (won or lost).
        Both are rare and handled by hand in Stripe's dashboard for now."""
        handlers = {
            "checkout.session.completed": self._paid,
            "checkout.session.async_payment_succeeded": self._paid,
            "charge.refunded": self._refunded,
            "charge.dispute.created": self._disputed,
        }
        try:
            event_id, type_, data = str(event["id"]), str(event["type"]), event["data"]["object"]
        except (KeyError, TypeError) as error:
            raise InvalidWebhookError("the delivery isn't a Stripe event") from error
        handler = handlers.get(type_)
        if handler is None:
            return
        if not await self.payments.first_delivery(event_id, type_):
            return
        try:
            await handler(data)
        except ValidationError as error:
            raise InvalidWebhookError(f"the {type_} event lacks what it needs") from error
        await self.session.commit()

    async def _paid(self, data: dict[str, Any]) -> None:
        session = _Session.model_validate(data)
        if session.payment_status != "paid":
            return  # a delayed payment method: async_payment_succeeded follows if it clears
        event_id = _event_of(session)
        if event_id is None or session.amount_total is None or session.currency is None:
            logger.warning("Checkout Session %s isn't an Event Pass; ignored", session.id)
            return
        event = await lock_event_if_exists(self.session, event_id)
        if event is None:
            logger.error("Checkout Session %s names no known event %s", session.id, event_id)
            return
        applies = event.frozen_at is None and event.plan == Plan.FREE
        payment = Payment(
            checkout_session=session.id,
            event_id=event_id,
            payment_intent=session.payment_intent,
            amount=session.amount_total,
            currency=session.currency,
            applied=applies,
        )
        if not await self.payments.add(payment):
            return  # the other of completed and async_payment_succeeded got here first
        await self._log(
            event,
            "payment.received",
            {
                "plan": Plan.PASS.value,
                "amount": payment.amount,
                "currency": payment.currency,
                "applied": applies,
            },
        )
        if applies:
            await PlanService(self.session, self.clock).switch(event_id, Plan.PASS)
        else:
            # Paid twice, or after locking in on the free plan: the money needs to go back.
            logger.error(
                "Checkout Session %s paid for event %s, which can't take a pass (plan %s, %s):"
                " refund it",
                session.id,
                event_id,
                event.plan.value,
                "locked in" if event.frozen_at else "not locked in",
            )

    async def _refunded(self, data: dict[str, Any]) -> None:
        charge = _Charge.model_validate(data)
        found = await self._payment(charge.payment_intent)
        if found is None:
            return
        event, payment = found
        before, refunded = payment.refunded, min(charge.amount_refunded, payment.amount)
        if refunded <= before:
            return  # an older refund event arriving late
        await self.payments.set_refunded(payment.checkout_session, refunded)
        full = refunded == payment.amount
        await self._log(
            event,
            "payment.refunded",
            {"amount": refunded - before, "currency": charge.currency, "full": full},
        )
        # Back to Free only for the payment that bought the pass (not one logged unapplied,
        # say beside a granted plan), before the freeze (the plan is bound after it), and when
        # no other payment still covers the event.
        if (
            full
            and payment.applied
            and event.frozen_at is None
            and event.plan == Plan.PASS
            and await self.payments.unrefunded(event.id) == 0
        ):
            await PlanService(self.session, self.clock).switch(event.id, Plan.FREE)

    async def _disputed(self, data: dict[str, Any]) -> None:
        dispute = _Dispute.model_validate(data)
        found = await self._payment(dispute.payment_intent)
        if found is None:
            return
        event, _ = found
        await self._log(
            event, "payment.disputed", {"amount": dispute.amount, "currency": dispute.currency}
        )

    async def _payment(self, payment_intent: str | None) -> tuple[Event, Payment] | None:
        """The payment behind a charge or dispute, and its event, both locked (the event
        first), or ``None`` if it isn't an Event Pass. One of ours that isn't recorded yet (its
        checkout event is still on its way) is refused, so Stripe retries this one later."""
        if payment_intent is None:
            return None
        payment = await self.payments.by_payment_intent(payment_intent)
        if payment is None:
            if await self.gateway.is_event_pass(payment_intent):
                raise PaymentNotRecordedError(
                    f"the Event Pass payment {payment_intent} isn't recorded yet; retry later"
                )
            logger.info("PaymentIntent %s isn't an Event Pass; ignored", payment_intent)
            return None
        event = await lock_event(self.session, payment.event_id)  # the foreign key keeps it
        return event, await self.payments.lock(payment.checkout_session)

    async def _log(self, event: Event, type_: str, payload: dict[str, CanonicalValue]) -> None:
        await AuditRepository(self.session, event.id).append(type_, payload, self.clock())


def _event_of(session: _Session) -> uuid.UUID | None:
    """The event an Event Pass session was created for: the same in the reference and the
    metadata, as ``StripeGateway`` sets them."""
    reference = session.client_reference_id
    if session.metadata.get("plan") != Plan.PASS.value:
        return None
    if reference is None or session.metadata.get("event_id") != reference:
        return None
    try:
        return uuid.UUID(reference)
    except ValueError:
        return None
