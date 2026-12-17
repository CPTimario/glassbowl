"""Event Pass payments

``payments`` holds one row per paid Stripe Checkout Session, ``stripe_events`` the webhook events
already handled, so a redelivered event changes nothing, and ``open_checkouts`` each event's
unexpired Checkout Session, so a second "Buy" returns to it. All private: the public audit log
carries only the amount and the pass.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "glassbowl_app"


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("checkout_session", sa.String(length=255), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("payment_intent", sa.String(length=255), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("refunded", sa.Integer(), server_default="0", nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount >= 0", name=op.f("ck_payments_amount_not_negative")),
        sa.CheckConstraint(
            "refunded BETWEEN 0 AND amount", name=op.f("ck_payments_refunded_within_amount")
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["events.id"],
            name=op.f("fk_payments_event_id_events"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("checkout_session", name=op.f("pk_payments")),
        sa.UniqueConstraint("payment_intent", name=op.f("uq_payments_payment_intent")),
    )
    op.create_index(op.f("ix_payments_event_id"), "payments", ["event_id"])
    op.create_table(
        "stripe_events",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("type", sa.String(length=100), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stripe_events")),
    )
    op.create_table(
        "open_checkouts",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("checkout_session", sa.String(length=255), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["events.id"],
            name=op.f("fk_open_checkouts_event_id_events"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_open_checkouts")),
    )
    # New tables get SELECT and INSERT by default (0003). Refunds update a payment; a new
    # checkout replaces an expired one.
    op.execute(f"GRANT UPDATE (refunded) ON payments TO {APP_ROLE}")
    op.execute(f"GRANT UPDATE ON open_checkouts TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_table("open_checkouts")
    op.drop_table("stripe_events")
    op.drop_index(op.f("ix_payments_event_id"), table_name="payments")
    op.drop_table("payments")
