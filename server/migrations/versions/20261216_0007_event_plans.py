"""Each event's plan

Every event gets a plan, ``FREE`` by default, and a custom plan its own entry limit. The plan is
bound to the event: a trigger refuses any change to it once the list is frozen. ``live_until``,
fixed at the freeze, says until when the event counts as live, for one live free event per
account.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLAN_IS_FINAL = """
CREATE FUNCTION events_reject_plan_change_when_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.frozen_at IS NOT NULL
        AND (NEW.plan, NEW.entry_limit, NEW.live_until)
            IS DISTINCT FROM (OLD.plan, OLD.entry_limit, OLD.live_until) THEN
        RAISE EXCEPTION 'the entry list is frozen: the plan can''t be changed';
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.add_column(
        "events", sa.Column("plan", sa.String(length=6), server_default="FREE", nullable=False)
    )
    op.add_column("events", sa.Column("entry_limit", sa.Integer(), nullable=True))
    op.add_column("events", sa.Column("live_until", sa.DateTime(timezone=True), nullable=True))
    # Events frozen before plans existed: live until the end of the day after their freeze.
    op.execute(
        "UPDATE events SET live_until = date_trunc('day', frozen_at AT TIME ZONE 'UTC')"
        " AT TIME ZONE 'UTC' + interval '2 days' WHERE frozen_at IS NOT NULL"
    )
    op.create_check_constraint(
        op.f("ck_events_frozen_with_live_until"),
        "events",
        "(frozen_at IS NULL) = (live_until IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_events_plan_known"), "events", "plan IN ('FREE', 'PASS', 'CUSTOM')"
    )
    op.create_check_constraint(
        op.f("ck_events_entry_limit_for_custom"),
        "events",
        "(plan = 'CUSTOM') = (entry_limit IS NOT NULL)"
        " AND (entry_limit IS NULL OR entry_limit BETWEEN 1 AND 20000)",
    )
    op.execute(PLAN_IS_FINAL)
    op.execute(
        "CREATE TRIGGER events_plan_is_final BEFORE UPDATE ON events"
        " FOR EACH ROW EXECUTE FUNCTION events_reject_plan_change_when_frozen()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER events_plan_is_final ON events")
    op.execute("DROP FUNCTION events_reject_plan_change_when_frozen()")
    op.drop_constraint(op.f("ck_events_frozen_with_live_until"), "events", type_="check")
    op.drop_constraint(op.f("ck_events_entry_limit_for_custom"), "events", type_="check")
    op.drop_constraint(op.f("ck_events_plan_known"), "events", type_="check")
    op.drop_column("events", "live_until")
    op.drop_column("events", "entry_limit")
    op.drop_column("events", "plan")
