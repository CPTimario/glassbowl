"""Event logos

A paid event's logo for the presenter window. The app may replace or remove it, so it gets
DELETE on the table besides the default SELECT and INSERT.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "glassbowl_app"


def upgrade() -> None:
    op.create_table(
        "event_logos",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("content_type", sa.String(length=20), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "content_type IN ('image/png', 'image/svg+xml')",
            name=op.f("ck_event_logos_type_known"),
        ),
        sa.CheckConstraint(
            "octet_length(digest) = 32", name=op.f("ck_event_logos_digest_32_bytes")
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["events.id"],
            name=op.f("fk_event_logos_event_id_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_event_logos")),
    )
    op.execute(f"GRANT DELETE ON event_logos TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_table("event_logos")
