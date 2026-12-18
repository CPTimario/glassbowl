"""Invite email status

``event_members.invite_email_failed``: whether the latest invite email to an operator failed to
send, so People can say so and offer to send it again. The invite stands either way. The app
already has UPDATE on ``event_members`` (migration 0003).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "event_members",
        sa.Column("invite_email_failed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("event_members", "invite_email_failed")
