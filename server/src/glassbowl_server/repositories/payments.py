"""Payments and the Stripe events already handled. The webhook has no signed-in account: Stripe's
signature is what authorises it, so nothing here is scoped to a tenant."""

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.models import Event, OpenCheckout, Payment, StripeEvent
from glassbowl_server.payments import Checkout


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def first_delivery(self, stripe_event_id: str, type_: str) -> bool:
        """Record the Stripe event as handled; ``False`` if it already was (a redelivery)."""
        inserted = await self.session.scalar(
            insert(StripeEvent)
            .values(id=stripe_event_id, type=type_)
            .on_conflict_do_nothing()
            .returning(StripeEvent.id)
        )
        return inserted is not None

    async def lock_event(self, event_id: uuid.UUID) -> Event | None:
        """The event row, locked as ``EntryRepository.lock_event`` locks it, or ``None`` if there
        is no such event. Locked before anything references it, so a freeze and a payment for
        the same event wait for each other instead of deadlocking."""
        query = (
            select(Event)
            .where(Event.id == event_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        return (await self.session.scalars(query)).one_or_none()

    async def add(self, payment: Payment) -> bool:
        """``False`` if the Checkout Session is already recorded."""
        inserted = await self.session.scalar(
            insert(Payment)
            .values(
                checkout_session=payment.checkout_session,
                event_id=payment.event_id,
                payment_intent=payment.payment_intent,
                amount=payment.amount,
                currency=payment.currency,
                applied=payment.applied,
            )
            .on_conflict_do_nothing(index_elements=[Payment.checkout_session])
            .returning(Payment.checkout_session)
        )
        return inserted is not None

    async def by_payment_intent(self, payment_intent: str) -> Payment | None:
        query = select(Payment).where(Payment.payment_intent == payment_intent)
        return (await self.session.scalars(query)).one_or_none()

    async def lock(self, checkout_session: str) -> Payment:
        query = (
            select(Payment)
            .where(Payment.checkout_session == checkout_session)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self.session.scalars(query)).one()

    async def set_refunded(self, checkout_session: str, refunded: int) -> None:
        await self.session.execute(
            update(Payment)
            .where(Payment.checkout_session == checkout_session)
            .values(refunded=refunded)
        )

    async def unrefunded(self, event_id: uuid.UUID) -> int:
        """How many of the event's payments aren't fully refunded."""
        query = select(func.count()).where(
            Payment.event_id == event_id, Payment.refunded < Payment.amount
        )
        return await self.session.scalar(query) or 0

    async def open_checkout(self, event_id: uuid.UUID) -> OpenCheckout | None:
        return await self.session.get(OpenCheckout, event_id, populate_existing=True)

    async def keep_open_checkout(
        self, event_id: uuid.UUID, checkout: Checkout, expires_at: datetime
    ) -> None:
        values = {
            "checkout_session": checkout.session_id,
            "url": checkout.url,
            "expires_at": expires_at,
        }
        await self.session.execute(
            insert(OpenCheckout)
            .values(event_id=event_id, **values)
            .on_conflict_do_update(index_elements=[OpenCheckout.event_id], set_=values)
        )
