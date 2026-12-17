"""Each event's plan and what it allows (issue #34). Pure rules: the services check them.

The numbers are the proposal in RD-18, pending the load test in #28: change them here only.
Verification is never limited by plan: nothing public reads it.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from glassbowl_server.entries.parsing import MAX_ENTRIES
from glassbowl_server.errors import PlanLimitExceededError
from glassbowl_server.models import Event, Plan

FREE_ENTRIES = 1_000
FREE_ROUNDS = 3
PASS_ENTRIES = 5_000
CUSTOM_MAX_ENTRIES = MAX_ENTRIES
"""A custom plan's entry limit is set per event, up to the import limit. The ``events`` check
constraint (models and migration 0007) repeats it as 20000; a test keeps them equal."""

CONTACT = "hello@glassbowl.app"

Lift = Literal["event_pass", "contact"]


@dataclass(frozen=True)
class Limits:
    entries: int
    rounds: int | None
    """``None``: unlimited."""
    operators: bool
    logo: bool


def limits_of(plan: Plan, entry_limit: int | None = None) -> Limits:
    """What ``plan`` allows; ``entry_limit`` is a custom plan's own."""
    match plan:
        case Plan.FREE:
            return Limits(FREE_ENTRIES, FREE_ROUNDS, operators=False, logo=False)
        case Plan.PASS:
            return Limits(PASS_ENTRIES, None, operators=True, logo=True)
        case Plan.CUSTOM:
            if entry_limit is None or not 1 <= entry_limit <= CUSTOM_MAX_ENTRIES:
                raise ValueError(
                    f"a custom plan needs an entry limit of 1 to {CUSTOM_MAX_ENTRIES:,}"
                )
            return Limits(entry_limit, None, operators=True, logo=True)


def event_limits(event: Event) -> Limits:
    return limits_of(event.plan, event.entry_limit)


_NAMES = {Plan.FREE: "Free", Plan.PASS: "Event Pass", Plan.CUSTOM: "custom"}


def _exceeded(
    plan: Plan, limit: str, what: str, allowed: int | None, requested: int | None
) -> PlanLimitExceededError:
    """The error for ``limit``, saying what lifts it: the Event Pass from Free when the pass
    allows it, contact otherwise."""
    passing = limits_of(Plan.PASS)
    lifts_to_pass = plan == Plan.FREE and (
        limit != "entries" or (requested is not None and requested <= passing.entries)
    )
    lift: Lift = "event_pass" if lifts_to_pass else "contact"
    to_pass = f" to {passing.entries:,} entries" if limit == "entries" else ""
    remedy = (
        f"The Event Pass lifts it{to_pass}."
        if lift == "event_pass"
        else f"For more, contact us at {CONTACT}."
    )
    details: dict[str, object] = {"limit": limit, "plan": plan.value, "lift": lift}
    if allowed is not None:
        details["allowed"] = allowed
    if requested is not None:
        details["requested"] = requested
    return PlanLimitExceededError(f"The {_NAMES[plan]} plan {what}. {remedy}", details)


def check_entries(event: Event, count: int) -> None:
    allowed = event_limits(event).entries
    if count > allowed:
        what = f"allows up to {allowed:,} entries; this list has {count:,}"
        raise _exceeded(event.plan, "entries", what, allowed, count)


def check_pass_covers(entries: int) -> None:
    """Before checkout: the Event Pass has to cover the list, or buying it wouldn't help."""
    allowed = PASS_ENTRIES
    if entries > allowed:
        what = f"allows up to {allowed:,} entries; this list has {entries:,}"
        raise _exceeded(Plan.PASS, "entries", what, allowed, entries)


def check_rounds(event: Event, count: int) -> None:
    """``count``: how many rounds the event would have."""
    allowed = event_limits(event).rounds
    if allowed is not None and count > allowed:
        what = f"allows up to {allowed} rounds"
        raise _exceeded(event.plan, "rounds", what, allowed, count)


def check_operators(event: Event) -> None:
    if not event_limits(event).operators:
        raise _exceeded(
            event.plan, "operators", "is for the owner alone: it can't have operators", None, None
        )


def check_logo(event: Event) -> None:
    if not event_limits(event).logo:
        raise _exceeded(event.plan, "logo", "shows the Glassbowl badge, not a logo", None, None)


def check_freeze(
    event: Event, *, entries: int, rounds: int, operators: int, others_live: int
) -> None:
    """Everything the plan limits, as the list is frozen and the plan with it: the entries, and
    the rounds and operators again (an event moved back to Free before its freeze keeps those it
    had), and one live free event per account."""
    check_entries(event, entries)
    check_rounds(event, rounds)
    if operators > 0:
        check_operators(event)
    check_free_events(event, others_live)


def check_free_events(event: Event, others_active: int) -> None:
    """One active free event per account: ``others_active`` counts the owner's other free events
    that are live (see ``live_until``)."""
    if event.plan == Plan.FREE and others_active > 0:
        what = "allows one live event at a time, and another of yours hasn't finished yet"
        raise _exceeded(event.plan, "free_events", what, 1, others_active + 1)


def live_until(event: Event, frozen_at: datetime) -> datetime:
    """Until when an event going live at ``frozen_at`` counts as live: the end of its day in its
    time zone (UTC without one), and never before the end of the day after it went live. Fixed at
    the freeze, so changing the date later doesn't end it early."""
    floor = datetime.combine(frozen_at.astimezone(UTC).date() + timedelta(days=2), time(), UTC)
    if event.date is None:
        return floor
    zone = ZoneInfo(event.time_zone) if event.time_zone else UTC
    return max(floor, datetime.combine(event.date + timedelta(days=1), time(), zone))
