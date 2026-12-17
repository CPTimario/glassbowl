"""When an event's private columns are deleted.

Every column of the entry list but the ID (the label included) is private. It's kept for the
event's ``retention_days`` after the event, then the retention sweep (``services/retention.py``)
clears it. Public IDs, private hashes and the audit log stay, so the pool root, the draws and the
audit bundle are unchanged and still verify.

"After the event" counts from the end of the later of the event's date and the day of its last
audit record, in its time zone (UTC without one): a date set wrongly, or draws that run past it,
can't have the list deleted while the event is still going. An event with neither a date nor a
frozen list isn't over, so nothing is due for it.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from glassbowl_server.models import Event

DEFAULT_DAYS = 30
MAX_DAYS = 365


def deletion_due(event: Event, last_record: datetime | None) -> datetime | None:
    """When ``event``'s private columns fall due for deletion, given the time of its last audit
    record; ``None`` while it can't be said to be over."""
    if event.frozen_at is None and event.date is None:
        return None
    zone = ZoneInfo(event.time_zone) if event.time_zone else UTC
    days: list[date] = [d for d in (event.date,) if d is not None]
    if last_record is not None:
        days.append(last_record.astimezone(zone).date())
    if not days:
        return None
    last_day = max(days)
    return datetime.combine(last_day + timedelta(days=event.retention_days + 1), time(), zone)
