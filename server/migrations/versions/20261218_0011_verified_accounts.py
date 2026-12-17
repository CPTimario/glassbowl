"""Verified accounts

``accounts.verified_at``: when the account first used a sign-in link, which proves it owns its
email address. Accounts made by an invitation have it unset until their first sign-in. Accounts
that already signed in (they have a session) or own an event (only signed-in accounts create
events) are verified as of when they were created.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "UPDATE accounts SET verified_at = created_at"
        " WHERE id IN (SELECT account_id FROM sessions)"
        " OR id IN (SELECT account_id FROM event_members WHERE role = 'owner')"
    )


def downgrade() -> None:
    op.drop_column("accounts", "verified_at")
