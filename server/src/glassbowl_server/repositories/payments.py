"""Payments and the Polar webhook deliveries already handled. The webhook has no signed-in
account: Polar's signature is what authorises it, so nothing here is scoped to a tenant."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.integrations.payments import Checkout
from glassbowl_server.models import HandledWebhook, OpenCheckout, Payment


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def first_delivery(self, delivery_id: str, type_: str) -> bool:
        """Record the delivery as handled; ``False`` if it already was (a redelivery)."""
        inserted = await self.session.scalar(
            insert(HandledWebhook)
            .values(id=delivery_id, type=type_)
            .on_conflict_do_nothing()
            .returning(HandledWebhook.id)
        )
        return inserted is not None

    async def add(self, payment: Payment) -> bool:
        """``False`` if the order is already recorded."""
        inserted = await self.session.scalar(
            insert(Payment)
            .values(
                order_id=payment.order_id,
                event_id=payment.event_id,
                checkout_id=payment.checkout_id,
                amount=payment.amount,
                currency=payment.currency,
                applied=payment.applied,
            )
            .on_conflict_do_nothing(index_elements=[Payment.order_id])
            .returning(Payment.order_id)
        )
        return inserted is not None

    async def checkout_paid(self, checkout_id: str) -> bool:
        """Whether an order from this checkout is recorded."""
        query = select(Payment.order_id).where(Payment.checkout_id == checkout_id)
        return await self.session.scalar(query) is not None

    async def get(self, order_id: str) -> Payment | None:
        return await self.session.get(Payment, order_id)

    async def lock(self, order_id: str) -> Payment:
        query = (
            select(Payment)
            .where(Payment.order_id == order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self.session.scalars(query)).one()

    async def set_refunded(self, order_id: str, refunded: int) -> None:
        await self.session.execute(
            update(Payment).where(Payment.order_id == order_id).values(refunded=refunded)
        )

    async def unrefunded(self, event_id: uuid.UUID) -> int:
        """How many of the event's payments aren't fully refunded."""
        query = select(func.count()).where(
            Payment.event_id == event_id, Payment.refunded < Payment.amount
        )
        return await self.session.scalar(query) or 0

    async def open_checkout(self, event_id: uuid.UUID) -> OpenCheckout | None:
        return await self.session.get(OpenCheckout, event_id, populate_existing=True)

    async def keep_open_checkout(self, event_id: uuid.UUID, checkout: Checkout) -> None:
        values = {
            "checkout_id": checkout.checkout_id,
            "url": checkout.url,
            "expires_at": checkout.expires_at,
        }
        await self.session.execute(
            insert(OpenCheckout)
            .values(event_id=event_id, **values)
            .on_conflict_do_update(index_elements=[OpenCheckout.event_id], set_=values)
        )
