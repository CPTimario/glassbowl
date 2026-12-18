"""Each event's plan and what it allows (issue #34). Pure rules: the services check them.

The numbers are the proposal in RD-18, pending the load test in #28: change them here only.
Verification is never limited by plan: nothing public reads it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from glassbowl_server.entries.parsing import MAX_ENTRIES
from glassbowl_server.errors import FreeEventCapError, PlanLimitExceededError
from glassbowl_server.models import Event, Plan
from glassbowl_server.rate_limits import Rate, retry_after

FREE_ENTRIES = 1_000
FREE_ROUNDS = 3
PASS_ENTRIES = 3_000
PASS_OPERATORS = 3
"""Operators an Event Pass event may have, invited ones who haven't signed in yet included."""
CUSTOM_MAX_ENTRIES = MAX_ENTRIES
"""A custom plan's entry limit is set per event, up to the import limit. The ``events`` check
constraint (models and migration 0007) repeats it as 20000; a test keeps them equal."""

CONTACT = "hello@glassbowl.app"

FREE_LIVE_EVENTS = 2
"""Free events one account may have live at once (see ``live_until``). An Event Pass event
doesn't count."""

FREE_EVENTS_PER_MONTH = Rate(10, timedelta(days=30))
"""The default cap on free events one account may start (``GB_LIMITS_FREE_EVENTS_PER_MONTH``)."""

Lift = Literal["event_pass"] | None
"""What lifts a limit; ``None`` (JSON ``null``) when nothing does: the Event Pass is the largest
plan until custom plans are designed (#50)."""


@dataclass(frozen=True)
class Limits:
    entries: int
    rounds: int | None
    """``None``: unlimited."""
    operators: bool
    logo: bool
    max_operators: int = 0


def limits_of(plan: Plan, entry_limit: int | None = None) -> Limits:
    """What ``plan`` allows; ``entry_limit`` is a custom plan's own."""
    match plan:
        case Plan.FREE:
            return Limits(FREE_ENTRIES, FREE_ROUNDS, operators=False, logo=False)
        case Plan.PASS:
            return Limits(
                PASS_ENTRIES, None, operators=True, logo=True, max_operators=PASS_OPERATORS
            )
        case Plan.CUSTOM:
            if entry_limit is None or not 1 <= entry_limit <= CUSTOM_MAX_ENTRIES:
                raise ValueError(
                    f"a custom plan needs an entry limit of 1 to {CUSTOM_MAX_ENTRIES:,}"
                )
            return Limits(
                entry_limit, None, operators=True, logo=True, max_operators=PASS_OPERATORS
            )


def event_limits(event: Event) -> Limits:
    return limits_of(event.plan, event.entry_limit)


_NAMES = {Plan.FREE: "Free", Plan.PASS: "Event Pass", Plan.CUSTOM: "custom"}


@dataclass(frozen=True)
class LiveEvent:
    """One of the owner's free events that counts as live, and until when."""

    name: str
    live_until: datetime


def _exceeded(
    plan: Plan,
    limit: str,
    what: str,
    allowed: int | None,
    requested: int | None,
    **extra: object,
) -> PlanLimitExceededError:
    """The error for ``limit``, saying what lifts it: the Event Pass from Free when the pass
    allows it, nothing otherwise. ``extra`` goes into the details as it is."""
    passing = limits_of(Plan.PASS)
    lifts_to_pass = plan == Plan.FREE and (
        limit != "entries" or (requested is not None and requested <= passing.entries)
    )
    lift: Lift = "event_pass" if lifts_to_pass else None
    to_pass = f" to {passing.entries:,} entries" if limit == "entries" else ""
    if lifts_to_pass:
        remedy = f"The Event Pass lifts it{to_pass}."
    elif limit == "operators":
        remedy = "Remove an operator to invite someone else."
    else:
        remedy = f"The Event Pass, up to {passing.entries:,} entries, is the largest plan for now."
    details: dict[str, object] = {"limit": limit, "plan": plan.value, "lift": lift}
    if allowed is not None:
        details["allowed"] = allowed
    if requested is not None:
        details["requested"] = requested
    details |= extra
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


def check_operators(event: Event, current: int = 0) -> None:
    """Whether the event may have one more operator than its ``current`` count."""
    limits = event_limits(event)
    if not limits.operators:
        raise _exceeded(
            event.plan, "operators", "is for the owner alone: it can't have operators", None, None
        )
    if current >= limits.max_operators:
        what = f"allows up to {limits.max_operators} operators, invited ones included"
        raise _exceeded(event.plan, "operators", what, limits.max_operators, current + 1)


def check_logo(event: Event) -> None:
    if not event_limits(event).logo:
        raise _exceeded(event.plan, "logo", "shows the Glassbowl badge, not a logo", None, None)


def check_freeze(
    event: Event, *, entries: int, rounds: int, operators: int, others_live: Sequence[LiveEvent]
) -> None:
    """Everything the plan limits, as the list is frozen and the plan with it: the entries, and
    the rounds and operators again (an event moved back to Free before its freeze keeps those it
    had), and the live free events per account."""
    check_entries(event, entries)
    check_rounds(event, rounds)
    if operators > 0:
        check_operators(event, operators - 1)
    check_free_events(event, others_live)


def check_free_events(event: Event, others_live: Sequence[LiveEvent]) -> None:
    """At most ``FREE_LIVE_EVENTS`` live free events per account: ``others_live`` are the owner's
    other free events that are live (see ``live_until``), soonest to end first as the
    repository lists them. The refusal's details carry the cap (``allowed``) and each of them
    in that order (``live``), so the app can say when the first slot frees up."""
    if event.plan != Plan.FREE or len(others_live) < FREE_LIVE_EVENTS:
        return
    first = min(other.live_until for other in others_live)
    what = (
        f"allows {FREE_LIVE_EVENTS} live events at a time, and yours haven't finished yet;"
        f" the first slot frees up at {_iso(first)}"
    )
    live = [{"name": other.name, "live_until": _iso(other.live_until)} for other in others_live]
    requested = len(others_live) + 1
    raise _exceeded(event.plan, "free_events", what, FREE_LIVE_EVENTS, requested, live=live)


def _iso(at: datetime) -> str:
    """``2027-04-03T00:00:00Z``, as the API writes its other times."""
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def live_until(event: Event, frozen_at: datetime) -> datetime:
    """Until when an event going live at ``frozen_at`` counts as live: the end of its day, and
    never before the end of the day after it went live, both in its time zone (UTC without one).
    Fixed at the freeze, so changing the date later doesn't end it early."""
    zone = ZoneInfo(event.time_zone) if event.time_zone else UTC
    went_live = frozen_at.astimezone(zone).date()
    floor = datetime.combine(went_live + timedelta(days=2), time(), zone)
    if event.date is None:
        return floor.astimezone(UTC)
    day_ends = datetime.combine(event.date + timedelta(days=1), time(), zone)
    return max(floor, day_ends).astimezone(UTC)


def check_free_event_cap(started: list[datetime], now: datetime, cap: Rate) -> None:
    """Whether the account may start another free event, given when it started the free events
    it still has in ``cap``'s window (oldest first)."""
    recent = [at for at in started if at > now - cap.per]
    if len(recent) < cap.count:
        return
    wait = (recent[-cap.count] + cap.per - now).total_seconds()
    raise FreeEventCapError(
        f"you've started {len(recent)} free events in the last {_window(cap.per)}, the most"
        f" the free plan allows; buy an Event Pass for one of them, or email {CONTACT}",
        {"limit": "free_events_per_month", "cap": cap.count, "retry_after": retry_after(wait)},
    )


def _window(per: timedelta) -> str:
    """``30 days``, ``12 hours``, ``1 hour``."""
    count, unit = (per.days, "day") if per.days else (max(1, per.seconds // 3600), "hour")
    return f"{count} {unit}" if count == 1 else f"{count} {unit}s"
