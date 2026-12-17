"""Payments through Polar

Polar replaces Stripe (#72): a payment is named by its Polar order, a checkout by its Polar
checkout session, and handled webhook deliveries by Polar's ``webhook-id``. Columns and tables
are renamed rather than recreated, so the grants from 0008 (``UPDATE (refunded)`` on
``payments``, ``UPDATE`` on ``open_checkouts``) carry over. No Stripe payment was ever taken
outside development databases.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-17
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("payments", "checkout_session", new_column_name="order_id")
    op.alter_column("payments", "payment_intent", new_column_name="checkout_id")
    op.execute(
        "ALTER TABLE payments RENAME CONSTRAINT uq_payments_payment_intent"
        " TO uq_payments_checkout_id"
    )
    op.alter_column("open_checkouts", "checkout_session", new_column_name="checkout_id")
    op.rename_table("stripe_events", "handled_webhooks")
    op.execute(
        "ALTER TABLE handled_webhooks RENAME CONSTRAINT pk_stripe_events TO pk_handled_webhooks"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE handled_webhooks RENAME CONSTRAINT pk_handled_webhooks TO pk_stripe_events"
    )
    op.rename_table("handled_webhooks", "stripe_events")
    op.alter_column("open_checkouts", "checkout_id", new_column_name="checkout_session")
    op.execute(
        "ALTER TABLE payments RENAME CONSTRAINT uq_payments_checkout_id"
        " TO uq_payments_payment_intent"
    )
    op.alter_column("payments", "checkout_id", new_column_name="payment_intent")
    op.alter_column("payments", "order_id", new_column_name="checkout_session")
