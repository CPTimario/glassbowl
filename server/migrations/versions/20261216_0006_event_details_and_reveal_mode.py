"""Event details and each round's reveal mode

An event gets the day it happens, its time zone and the organiser shown publicly; a round gets
the reveal mode the presenter starts each batch in. All optional or defaulted, so existing rows
need nothing.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("events", sa.Column("date", sa.Date(), nullable=True))
    op.add_column("events", sa.Column("time_zone", sa.String(length=64), nullable=True))
    op.add_column("events", sa.Column("organiser", sa.String(length=200), nullable=True))
    op.add_column(
        "rounds",
        sa.Column("reveal_mode", sa.String(length=5), server_default="batch", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_rounds_reveal_mode_known"), "rounds", "reveal_mode IN ('batch', 'one')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_rounds_reveal_mode_known"), "rounds", type_="check")
    op.drop_column("rounds", "reveal_mode")
    op.drop_column("events", "organiser")
    op.drop_column("events", "time_zone")
    op.drop_column("events", "date")
