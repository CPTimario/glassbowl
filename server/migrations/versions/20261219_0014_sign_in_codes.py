"""Sign-in codes

Each sign-in request now emails a 6-digit code as well as the link, both on the same
``sign_in_tokens`` row: ``code_hash`` (only a hash of the code is stored) and ``code_attempts``
(codes tried, counted in the row so neither a restart nor a second instance resets it). Codes are
looked up by email, hence the index. The app already has UPDATE on ``sign_in_tokens`` (migration
0003), which counting attempts needs.

Outstanding sign-in links are deleted: they have no code, and each lasts 15 minutes anyway.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM sign_in_tokens")
    op.add_column("sign_in_tokens", sa.Column("code_hash", sa.LargeBinary(32), nullable=False))
    op.add_column(
        "sign_in_tokens",
        sa.Column("code_attempts", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_index(op.f("ix_sign_in_tokens_email"), "sign_in_tokens", ["email"])


def downgrade() -> None:
    op.drop_index(op.f("ix_sign_in_tokens_email"), table_name="sign_in_tokens")
    op.drop_column("sign_in_tokens", "code_attempts")
    op.drop_column("sign_in_tokens", "code_hash")
