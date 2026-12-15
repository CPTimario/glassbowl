"""Entry lists and the freeze

Before the freeze the app may replace an event's entries (so it gets DELETE on them); once
``events.frozen_at`` is set, triggers reject any change to that event's entries, except clearing
``private`` and ``label`` under the retention rule, and any change to its ``frozen_at`` and
``pool_root``.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "glassbowl_app"

ENTRIES_GUARD = """
CREATE FUNCTION entries_reject_change_when_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    old_frozen boolean := false;
    new_frozen boolean := false;
BEGIN
    -- FOR SHARE conflicts with the FOR NO KEY UPDATE lock the freeze holds, so a writer can't
    -- slip an entry in while a freeze is computing the pool root.
    IF TG_OP <> 'INSERT' THEN
        SELECT frozen_at IS NOT NULL INTO old_frozen FROM events WHERE id = OLD.event_id FOR SHARE;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        SELECT frozen_at IS NOT NULL INTO new_frozen FROM events WHERE id = NEW.event_id FOR SHARE;
    END IF;
    -- The one change allowed after the freeze: clearing private data under the retention rule.
    -- private_hash stays, so the pool root can still be recomputed.
    IF TG_OP = 'UPDATE' AND old_frozen
       AND NEW.event_id = OLD.event_id AND NEW.position = OLD.position
       AND NEW.public_id = OLD.public_id AND NEW.private_hash = OLD.private_hash
       AND NEW.source_row = OLD.source_row
       AND (NEW.private IS NULL OR NEW.private = OLD.private)
       AND (NEW.label IS NULL OR NEW.label IS NOT DISTINCT FROM OLD.label) THEN
        RETURN NEW;
    END IF;
    IF old_frozen OR new_frozen THEN
        RAISE EXCEPTION 'the entry list is frozen: % is not allowed', TG_OP
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END
$$
"""

TRUNCATE_GUARD = """
CREATE FUNCTION entries_reject_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'entries can only be replaced event by event, before the freeze'
        USING ERRCODE = 'restrict_violation';
END
$$
"""

FREEZE_GUARD = """
CREATE FUNCTION events_reject_unfreeze() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.frozen_at IS NOT NULL AND (NEW.frozen_at IS DISTINCT FROM OLD.frozen_at
                                      OR NEW.pool_root IS DISTINCT FROM OLD.pool_root) THEN
        RAISE EXCEPTION 'the entry list is frozen: the freeze can''t be changed'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    op.create_table(
        "entries",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("public_id", sa.String(length=200), nullable=False),
        sa.Column("label", sa.String(length=500), nullable=True),
        sa.Column("private", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("private_hash", sa.String(length=64), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "char_length(private_hash) = 64", name=op.f("ck_entries_private_hash_hex")
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_entries_position_not_negative")),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["events.id"],
            name=op.f("fk_entries_event_id_events"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id", "position", name=op.f("pk_entries")),
        sa.UniqueConstraint("event_id", "public_id", name=op.f("uq_entries_event_id")),
    )
    op.add_column("events", sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("events", sa.Column("pool_root", sa.LargeBinary(length=32), nullable=True))
    op.create_check_constraint(
        "frozen_with_root", "events", "(frozen_at IS NULL) = (pool_root IS NULL)"
    )
    op.execute(f"GRANT DELETE ON entries TO {APP_ROLE}")
    # Only for clearing private data under the retention rule; the trigger allows nothing else.
    op.execute(f"GRANT UPDATE (private, label) ON entries TO {APP_ROLE}")
    op.execute(ENTRIES_GUARD)
    op.execute(
        "CREATE TRIGGER entries_frozen_guard BEFORE INSERT OR UPDATE OR DELETE ON entries"
        " FOR EACH ROW EXECUTE FUNCTION entries_reject_change_when_frozen()"
    )
    op.execute(TRUNCATE_GUARD)
    op.execute(
        "CREATE TRIGGER entries_no_truncate BEFORE TRUNCATE ON entries"
        " FOR EACH STATEMENT EXECUTE FUNCTION entries_reject_truncate()"
    )
    op.execute(FREEZE_GUARD)
    op.execute(
        "CREATE TRIGGER events_freeze_is_final BEFORE UPDATE ON events"
        " FOR EACH ROW EXECUTE FUNCTION events_reject_unfreeze()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER events_freeze_is_final ON events")
    op.execute("DROP FUNCTION events_reject_unfreeze()")
    op.drop_constraint(op.f("ck_events_frozen_with_root"), "events", type_="check")
    op.drop_column("events", "pool_root")
    op.drop_column("events", "frozen_at")
    op.drop_table("entries")  # its triggers go with it
    op.execute("DROP FUNCTION entries_reject_change_when_frozen()")
    op.execute("DROP FUNCTION entries_reject_truncate()")
