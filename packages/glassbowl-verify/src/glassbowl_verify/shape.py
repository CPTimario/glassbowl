"""The shape every verifier holds a bundle to before checking it, the same as the audit page's
(``web/src/audit/verify.ts``), so an odd field gets the same verdict from both: integers are never
booleans or fractions, and times are UTC, ``YYYY-MM-DDTHH:MM:SS[.ffffff]Z``, and real dates."""

import re
from datetime import datetime
from typing import Any

from glassbowl_draw.canonical import MAX_SAFE_INTEGER

_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z", re.ASCII)


def is_well_formed(bundle: dict[str, Any]) -> bool:
    """Every field the checks read is there and of the right type. ``format`` and ``algorithm``
    are checked apart, so the verdict can name an unknown format."""
    return (
        isinstance(bundle.get("event"), str)
        and isinstance(bundle.get("raffleId"), str)
        and _is_int(bundle.get("upto"))
        and isinstance(bundle.get("audit"), list)
        and all(_is_audit_record(r) for r in bundle["audit"])
        and isinstance(bundle.get("draws"), list)
        and isinstance(bundle.get("batches"), list)
        and all(_is_batch(b) for b in bundle["batches"])
        and "entries" in bundle
        and (bundle["entries"] is None or _is_entries(bundle["entries"]))
    )


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= MAX_SAFE_INTEGER


def _is_text_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _is_time(value: object) -> bool:
    if not isinstance(value, str) or not _TIME.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_audit_record(r: object) -> bool:
    return (
        isinstance(r, dict)
        and _is_int(r.get("seq"))
        and isinstance(r.get("type"), str)
        and _is_time(r.get("at"))
        and isinstance(r.get("payload"), dict)
        and isinstance(r.get("prevHash"), str)
        and isinstance(r.get("hash"), str)
    )


def _is_beacon_copy(b: object) -> bool:
    return b is None or (
        isinstance(b, dict)
        and _is_int(b.get("round"))
        and isinstance(b.get("randomness"), str)
        and isinstance(b.get("signature"), str)
    )


def _is_batch(b: object) -> bool:
    return (
        isinstance(b, dict)
        and _is_int(b.get("round"))
        and _is_int(b.get("batch"))
        and isinstance(b.get("status"), str)
        and isinstance(b.get("commitment"), dict)
        and isinstance(b.get("commitmentHash"), str)
        and "beacon" in b
        and _is_beacon_copy(b["beacon"])
        and _is_text_list(b.get("winners"))
        and isinstance(b.get("replacements"), list)
        and all(isinstance(r, dict) for r in b["replacements"])
        and "voidReason" in b
        and (b["voidReason"] is None or isinstance(b["voidReason"], str))
    )


def _is_entries(e: object) -> bool:
    return (
        isinstance(e, dict)
        and _is_int(e.get("count"))
        and isinstance(e.get("poolRoot"), str)
        and isinstance(e.get("list"), list)
        and all(
            isinstance(x, dict)
            and isinstance(x.get("id"), str)
            and isinstance(x.get("privateHash"), str)
            and isinstance(x.get("leafHash"), str)
            for x in e["list"]
        )
    )
