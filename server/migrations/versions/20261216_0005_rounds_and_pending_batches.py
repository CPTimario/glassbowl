"""Rounds and pending batches

The app may update a round's settings (until its first batch, which the service checks) and
delete a pending batch once it is resolved; both tables are otherwise insert-only by default.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pending_batches",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("batch", sa.Integer(), nullable=False),
        sa.Column("beacon_round", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["events.id"],
            name=op.f("fk_pending_batches_event_id_events"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_pending_batches")),
    )
    op.create_index(op.f("ix_pending_batches_due_at"), "pending_batches", ["due_at"], unique=False)
    op.create_table(
        "rounds",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("prize", sa.String(length=200), nullable=False),
        sa.Column("winners", sa.Integer(), nullable=False),
        sa.Column("batch_size", sa.Integer(), nullable=False),
        sa.Column("alternates", sa.Integer(), nullable=False),
        sa.Column("prior_winners", sa.String(length=7), nullable=False),
        sa.Column("live_view", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "prior_winners IN ('EXCLUDE', 'INCLUDE')", name=op.f("ck_rounds_prior_winners_known")
        ),
        sa.CheckConstraint("alternates >= 0", name=op.f("ck_rounds_alternates_not_negative")),
        sa.CheckConstraint("batch_size >= 1", name=op.f("ck_rounds_batch_size_positive")),
        sa.CheckConstraint("number >= 1", name=op.f("ck_rounds_number_positive")),
        sa.CheckConstraint("winners >= 1", name=op.f("ck_rounds_winners_positive")),
        sa.ForeignKeyConstraint(
            ["event_id"], ["events.id"], name=op.f("fk_rounds_event_id_events"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("event_id", "number", name=op.f("pk_rounds")),
    )
    op.execute("GRANT UPDATE ON rounds TO glassbowl_app")
    op.execute("GRANT DELETE ON pending_batches TO glassbowl_app")


def downgrade() -> None:
    op.drop_table("rounds")
    op.drop_index(op.f("ix_pending_batches_due_at"), table_name="pending_batches")
    op.drop_table("pending_batches")
