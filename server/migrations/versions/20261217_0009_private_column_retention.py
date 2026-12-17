"""Deleting private columns after the event

Each event keeps its entries' private columns for ``retention_days`` after the event (30 unless
the organiser picks otherwise); the retention sweep then clears them (the entries trigger from
0004 already allows exactly that after the freeze) and records when in ``private_deleted_at``.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "events",
        sa.Column("retention_days", sa.Integer(), server_default="30", nullable=False),
    )
    op.add_column(
        "events", sa.Column("private_deleted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_events_retention_days_range"), "events", "retention_days BETWEEN 0 AND 365"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_events_retention_days_range"), "events", type_="check")
    op.drop_column("events", "private_deleted_at")
    op.drop_column("events", "retention_days")
