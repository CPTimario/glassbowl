"""``glassbowl-verify bundle.json``: the audit page's verdict, on your own machine."""

import argparse
import io
import json
import sys
import unicodedata
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TextIO

from glassbowl_verify import relays
from glassbowl_verify.verify import Transport, Verdict, verify_bundle

OK, MISMATCH, INCONCLUSIVE = 0, 1, 2
"""Exit codes: the draws check out; something doesn't match (or the file isn't a bundle); the
check couldn't finish (the file couldn't be read, say)."""

MAX_SHOWN = 400
"""Longest line shown, in characters: a line can quote the bundle."""

_SOURCES = {
    "drand": "every random number fetched from drand and checked against its public key",
    "bundle": "the record's copies, signed by drand, checked (drand wasn't asked or didn't answer)",
    "mixed": "random numbers from drand where it answered, the record's signed copies elsewhere",
    "none": "no random numbers used yet",
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="glassbowl-verify",
        description=(
            "Check a Glassbowl raffle's draws from its audit bundle (the file the audit page's"
            " Download button saves) and drand alone."
        ),
    )
    parser.add_argument("bundle", help="the bundle file, or - to read it from standard input")
    parser.add_argument(
        "--event", metavar="ID", help="the event ID it must be for (as in the audit page's address)"
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="don't ask drand; check the bundle's copies of drand's signatures instead",
    )
    parser.add_argument("--json", action="store_true", help="print the verdict as JSON")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    transport: Transport = relays.fetch,
    out: TextIO | None = None,
) -> int:
    args = _parser().parse_args(argv)
    if out is None:
        out = sys.stdout
        if isinstance(out, io.TextIOWrapper):  # e.g. a Windows console that can't show "✓"
            out.reconfigure(errors="backslashreplace")
    try:
        data = sys.stdin.buffer.read() if args.bundle == "-" else Path(args.bundle).read_bytes()
    except OSError as error:
        print(f"Can't read {args.bundle}: {error}", file=sys.stderr)
        return INCONCLUSIVE
    try:
        # Bytes, not the locale's text: a bundle is UTF-8, possibly saved with a byte-order mark.
        bundle = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError) as error:  # bad UTF-8 or JSON, huge or deep numbers
        print(f"{args.bundle} isn't a bundle: {_safe(str(error))}", file=sys.stderr)
        return MISMATCH
    verdict = verify_bundle(
        bundle, event_id=args.event, transport=None if args.offline else transport
    )
    print(json.dumps(asdict(verdict), indent=2) if args.json else _text(verdict), file=out)
    if verdict.ok:
        return OK
    return INCONCLUSIVE if verdict.inconclusive else MISMATCH


def _text(verdict: Verdict) -> str:
    return _checked_text(verdict) if verdict.ok else _failed_text(verdict)


def _checked_text(verdict: Verdict) -> str:
    s = verdict.summary
    counts = ", ".join(
        [
            _count(s.batches, "batch", "batches"),
            _count(s.winners, "winner", "winners"),
            _count(s.redraws, "redraw", "redraws"),
            _count(s.voids, "void", "voids"),
        ]
    )
    return "\n".join(
        [
            f"✓ Checked: {counts}.",
            f"  Random numbers: {_SOURCES[verdict.beacons]}.",
            f"  {_safe(_head(verdict))}",
            "  Compare that fingerprint with one shown at the event: a record cut short or"
            " rewritten afterwards would still check out on its own.",
        ]
    )


def _failed_text(verdict: Verdict) -> str:
    heading = "? Not checked" if verdict.inconclusive else "✗ Doesn't match"
    lines = [f"{heading}: {_safe(verdict.problem or '')}"]
    if verdict.difference:
        d = verdict.difference
        lines += [
            f"  {_safe(d.label)}: published {_safe(d.published)}, re-run here {_safe(d.rerun)}.",
            f"  {_safe(d.note)}",
        ]
    if verdict.checked:
        lines.append(f"  Checked before that: {', '.join(verdict.checked)}.")
    lines.append(f"  {_safe(_head(verdict))}")
    return "\n".join(lines)


def _head(verdict: Verdict) -> str:
    return f"Up to audit record {verdict.upto}, fingerprint {verdict.head or 'none'}."


def _count(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def _safe(text: str) -> str:
    """``text``, which may quote the bundle, made safe for a terminal: control and format
    characters (escape sequences that could redraw the screen) shown as ``\\x1b``-style escapes,
    and anything very long cut short."""
    shown = "".join(
        c.encode("unicode_escape").decode("ascii") if unicodedata.category(c)[0] == "C" else c
        for c in text
    )
    return shown if len(shown) <= MAX_SHOWN else f"{shown[:MAX_SHOWN]}…"


if __name__ == "__main__":
    raise SystemExit(main())
