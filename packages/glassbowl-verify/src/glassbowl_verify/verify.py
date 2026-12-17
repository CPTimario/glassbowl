"""Checking an event's draws from its audit bundle and drand alone, as the audit page's Verify
button does (``web/src/audit/verify.ts``), step for step and with the same verdicts:

1. the bundle is the expected event's, when one is named;
2. the audit log's hash chain is intact;
3. the entry list is the one locked in before the first draw (each leaf, and the root);
4. the draw events are the ones in the audit log;
5. replaying them with ``glassbowl-draw`` gives every commitment, status and winner, and each batch
   was locked in before its random number existed;
6. each random number is drand's own, fetched from drand's relays and checked against drand's
   public key (the signature in the bundle is checked too, and instead when no relay answers).

It stops at the first thing that doesn't match and says what it was, in plain words.

What it can't show alone: a whole log rewritten after the event, or its end cut off and
re-written, still links up and replays. Only a head seen earlier catches those, so the verdict
names the record it checked and its hash, to compare with one shown at the event.
"""

import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from http.client import HTTPException
from typing import Any, Literal

from glassbowl_draw import ALGORITHM
from glassbowl_draw.canonical import CanonicalJSONError, canonical_json
from glassbowl_draw.drand import (
    CHAIN_HASH,
    RELAYS,
    Beacon,
    BeaconSignatureInvalidError,
    DrandError,
    parse_beacon,
    round_time,
    verify_beacon,
)
from glassbowl_draw.merkle import entry_leaf_from_hash, leaf_hash, merkle_root_from_hashes
from glassbowl_draw.raffle import Batch, BatchStatus, Entry, ReplayError, replay_json
from glassbowl_verify import relays

BUNDLE_FORMAT = "glassbowl-bundle/v1"
GENESIS = "0" * 64
RELAY_TIMEOUT_S = 5.0
BEACONS_AT_ONCE = 4
REVEAL_CLOCK_SLACK_MS = 5000
"""How far before its drand round a reveal may be logged: the server's clock can be a little
behind drand's. A commit gets no such allowance: it must come before its round."""

Transport = Callable[[str, float], bytes]
Sources = Literal["drand", "bundle", "mixed", "none"]


@dataclass(frozen=True)
class Difference:
    """The first difference, side by side: "3rd winner of the batch · Published E-1277 · Re-run
    here E-1301"."""

    label: str
    published: str
    rerun: str
    note: str


@dataclass
class Summary:
    batches: int = 0
    winners: int = 0
    redraws: int = 0
    voids: int = 0
    beacons: int = 0

    def add(self, batch: Batch, revealed: bool) -> None:
        self.batches += 1
        if batch.status is BatchStatus.REVEALED:
            self.winners += len(batch.winners)
        if batch.status is BatchStatus.VOIDED:
            self.voids += 1
        self.redraws += len(batch.replacements)
        if revealed:
            self.beacons += 1


@dataclass
class Verdict:
    ok: bool
    inconclusive: bool
    """The check couldn't finish for a reason that says nothing about the draws: not a
    mismatch."""
    problem: str | None
    """What didn't match, in plain words; ``None`` when everything did."""
    at: int | None
    """The batch the first difference is in (an index into the bundle's batches), if any."""
    difference: Difference | None
    summary: Summary
    upto: int
    """The audit record the bundle goes up to, and its hash: the head to compare with one shown
    earlier."""
    head: str | None
    beacons: Sources
    """Where the random numbers were checked: drand's relays, the signatures in the bundle (no
    relay answered), or some of each."""
    checked: list[str] = field(default_factory=list)
    """Each commitment checked, as "Round 2 · Batch 1", in order."""


class Mismatch(Exception):
    def __init__(self, problem: str, at: int | None = None, difference: Difference | None = None):
        super().__init__(problem)
        self.problem = problem
        self.at = at
        self.difference = difference


def verify_bundle(
    bundle: Any,
    *,
    event_id: str | None = None,
    transport: Transport | None = relays.fetch,
) -> Verdict:
    """Check ``bundle`` (parsed JSON) end to end; as the record of ``event_id`` when given. With
    ``transport`` ``None``, drand isn't asked and the bundle's own signatures are checked. Never
    raises: the verdict says what's wrong."""
    summary = Summary()
    sources: set[str] = set()
    checked: list[str] = []
    upto, head = _position(bundle)

    def verdict(
        ok: bool,
        inconclusive: bool,
        problem: str | None,
        at: int | None = None,
        difference: Difference | None = None,
    ) -> Verdict:
        return Verdict(
            ok=ok,
            inconclusive=inconclusive,
            problem=problem,
            at=at,
            difference=difference,
            summary=summary,
            upto=upto,
            head=head,
            beacons=_sources(sources),
            checked=checked,
        )

    try:
        _check_shape(bundle)
        if event_id is not None and (bundle["event"] != event_id or bundle["raffleId"] != event_id):
            raise Mismatch("This record is for a different event from the one you named.")
        if bundle["raffleId"] != bundle["event"]:
            raise Mismatch("This record's draws are for a different event from its audit log.")
        _check_chain(bundle)
        entries = _check_entries(bundle)
        _check_draws(bundle)
        replayed = _replay(bundle, entries)
        if len(replayed) != len(bundle["batches"]):
            raise Mismatch(
                f"The record lists {len(bundle['batches'])} batches, but its draw log makes"
                f" {len(replayed)}."
            )
        fetched = _drand_beacons(replayed, transport) if transport is not None else {}
        for i, batch in enumerate(replayed):
            _check_batch(bundle, i, batch, fetched, sources)
            checked.append(_name(batch))
            summary.add(batch, revealed=_reveal_of(bundle, i) is not None)
        return verdict(True, False, None)
    except Mismatch as error:
        return verdict(False, False, error.problem, error.at, error.difference)
    except Exception as error:
        return verdict(False, True, f"The check couldn't finish on this machine ({error}).")


def _position(bundle: Any) -> tuple[int, str | None]:
    """The audit record the bundle claims to go up to, and its last record's hash, as far as they
    can be read before the bundle is checked."""
    upto = bundle.get("upto") if isinstance(bundle, dict) else None
    audit = bundle.get("audit") if isinstance(bundle, dict) else None
    last = audit[-1] if isinstance(audit, list) and audit else None
    head = last.get("hash") if isinstance(last, dict) else None
    position = upto if isinstance(upto, int) and not isinstance(upto, bool) else 0
    return position, (head if isinstance(head, str) else None)


# --- the bundle's shape ---------------------------------------------------------------------


def _check_shape(bundle: Any) -> None:
    if not isinstance(bundle, dict):
        raise Mismatch("This isn't a record this tool can read.")
    if bundle.get("format") != BUNDLE_FORMAT or bundle.get("algorithm") != ALGORITHM:
        raise Mismatch(
            f"This record is in a format this tool can't check ({bundle.get('format')})."
        )
    fine = (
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
    if not fine:
        raise Mismatch("This record is incomplete or malformed: it can't be checked.")


# The shape every verifier holds a bundle to, the same in the audit page's (``verify.ts``), so an
# odd field gets the same verdict from both: integers are never booleans or fractions, and times
# are UTC, ``YYYY-MM-DDTHH:MM:SS[.ffffff]Z``, and real dates.

_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z", re.ASCII)
_MAX_SAFE = 2**53 - 1


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= _MAX_SAFE


def _is_text_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def is_time(value: object) -> bool:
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
        and is_time(r.get("at"))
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


# --- the audit log ------------------------------------------------------------------------


def _check_chain(bundle: dict[str, Any]) -> None:
    """``hash_n = SHA-256(prevHash ‖ JCS({eventId, seq, type, at, payload}))``, as the server's
    ``audit/chain.py`` defines it."""
    previous = GENESIS
    for i, record in enumerate(bundle["audit"]):
        where = f"Audit record {i + 1}"
        if record["seq"] != i + 1:
            raise Mismatch(f"{where} is missing: the log jumps to record {record.get('seq')}.")
        if record.get("prevHash") != previous:
            raise Mismatch(f"{where} doesn't link to the record before it.")
        body = {
            "eventId": bundle["event"],
            "seq": record["seq"],
            "type": record.get("type"),
            "at": record.get("at"),
            "payload": record.get("payload"),
        }
        try:
            hashed = hashlib.sha256(bytes.fromhex(previous) + canonical_json(body)).hexdigest()
        except CanonicalJSONError:
            raise Mismatch(
                f"{where} ({record.get('type')}) holds values a record can't have."
            ) from None
        if hashed != record.get("hash"):
            raise Mismatch(
                f"{where} ({record.get('type')}) has been changed: its fingerprint doesn't match"
                " what it says."
            )
        previous = record["hash"]
    last = bundle["audit"][-1]["seq"] if bundle["audit"] else None
    if last != bundle["upto"]:
        raise Mismatch(
            f"The record says it goes up to audit record {bundle['upto']}, but it doesn't."
        )


# --- the entry list -----------------------------------------------------------------------


def _check_entries(bundle: dict[str, Any]) -> list[Entry]:
    frozen = [r for r in bundle["audit"] if r["type"] == "entries.frozen"]
    first_draw = next((r for r in bundle["audit"] if r["type"].startswith("draw.")), None)
    if len(frozen) > 1:
        raise Mismatch("The audit log locks in the entry list more than once.")
    entries = bundle["entries"]
    if not frozen or entries is None:
        if first_draw is not None:
            raise Mismatch("There were draws, but the record has no locked-in entry list.")
        return []
    locked = frozen[0]
    if first_draw is not None and first_draw["seq"] < locked["seq"]:
        raise Mismatch("The entry list was locked in after the first draw.")
    entry_list, count, pool_root = entries["list"], entries.get("count"), entries.get("poolRoot")
    payload = locked["payload"] if isinstance(locked["payload"], dict) else {}
    if (
        not _same_json(payload.get("count"), count)
        or not _same_json(payload.get("poolRoot"), pool_root)
        or len(entry_list) != count
    ):
        raise Mismatch("The entry list isn't the one the audit log says was locked in.")
    hashes = []
    for entry in entry_list:
        try:
            leaf = leaf_hash(entry_leaf_from_hash(entry["id"], entry["privateHash"])).hex()
        except (KeyError, TypeError, ValueError, CanonicalJSONError):
            raise Mismatch(f"Entry {entry.get('id')} isn't a valid entry.") from None
        if leaf != entry.get("leafHash"):
            raise Mismatch(f"Entry {entry['id']} doesn't match its fingerprint.")
        hashes.append(bytes.fromhex(leaf))
    if hashes and merkle_root_from_hashes(hashes).hex() != pool_root:
        raise Mismatch(
            "The entry list doesn't match the fingerprint locked in before the draws: an entry was"
            " changed, added or removed."
        )
    return [Entry(id=e["id"], private_hash=e["privateHash"]) for e in entry_list]


# --- the draw log and its replay ----------------------------------------------------------


def _draw_records(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in bundle["audit"] if r["type"].startswith("draw.")]


def _check_draws(bundle: dict[str, Any]) -> None:
    """The bundle's draw events are the ``event`` of each ``draw.*`` audit record, in order."""
    logged = _draw_records(bundle)
    if len(logged) != len(bundle["draws"]):
        raise Mismatch("The draw log and the audit log don't list the same draws.")
    for i, record in enumerate(logged):
        payload = record["payload"] if isinstance(record["payload"], dict) else {}
        if not _same_json(payload.get("event"), bundle["draws"][i]):
            raise Mismatch(
                f"Draw {i + 1} in the draw log isn't the one in audit record {record['seq']}."
            )


def _replay(bundle: dict[str, Any], entries: list[Entry]) -> list[Batch]:
    try:
        return replay_json(bundle["raffleId"], entries, bundle["draws"])
    except ReplayError as error:
        if error.event_index is not None:
            records = _draw_records(bundle)
            seq = records[error.event_index]["seq"] if error.event_index < len(records) else "?"
            raise Mismatch(
                f"Audit record {seq} breaks the draw rules ({error.code}): it couldn't have"
                " happened."
            ) from None
        raise Mismatch(f"The draws couldn't be re-run: {error}") from None
    except ValueError as error:
        raise Mismatch(f"The draws couldn't be re-run: {error}") from None


def _check_batch(  # noqa: C901 - the browser's checks, one after another
    bundle: dict[str, Any],
    i: int,
    replayed: Batch,
    beacons: Mapping[int, Beacon],
    sources: set[str],
) -> None:
    published = bundle["batches"][i]
    name = _name(replayed)
    commit = next((r for r in _records_about(bundle, i) if r["type"] == "draw.commit"), None)
    if (
        not _same_json(published.get("commitment"), replayed.commitment)
        or published.get("commitmentHash") != replayed.commitment_hash.hex()
    ):
        raise Mismatch(f"{name}: what was locked in isn't what re-running the draws gives.", i)
    if commit is None or not _same_json(
        commit["payload"].get("commitmentHash"), replayed.commitment_hash.hex()
    ):
        raise Mismatch(f"{name}: the audit log locked in something else.", i)
    round_ = replayed.commitment["beaconRound"]
    assert isinstance(round_, int)
    if not _ms(commit["at"]) < round_time(round_) * 1000:
        raise Mismatch(
            f"{name} was locked in after drand's round {round_} was already out, so its random"
            " number was known.",
            i,
        )
    status = str(replayed.status)
    if published.get("status") != status:
        raise Mismatch(
            f"{name}: the record says {_words(published.get('status'))}, but re-running the draws"
            f" says {_words(status)}.",
            i,
        )
    if not _same_json(published["winners"], replayed.winners):
        raise Mismatch(
            f"{name}: the published winners are {_list(published['winners'])}; re-running the"
            f" draw gives {_list(replayed.winners)}.",
            i,
            _winners_difference(published["winners"], replayed),
        )
    replacements = [
        {"entryId": r.entry_id, "replacedBy": r.replaced_by, "reason": r.reason}
        for r in replayed.replacements
    ]
    if (
        not _same_json(published["replacements"], replacements)
        or published.get("voidReason") != replayed.void_reason
    ):
        raise Mismatch(f"{name}: its redraws or void aren't the ones in the audit log.", i)

    reveal = _reveal_of(bundle, i)
    if reveal is None:
        return
    used, revealed_at = reveal
    if _ms(revealed_at) < round_time(round_) * 1000 - REVEAL_CLOCK_SLACK_MS:
        raise Mismatch(f"{name} was revealed before drand's round {round_} came out.", i)
    copy = published.get("beacon")
    if copy is not None and copy.get("round") != round_:
        raise Mismatch(f"{name}: the record's copy of drand's beacon is for another round.", i)
    from_drand = beacons.get(round_)
    # The bundle's own copy of drand's signature has to be genuine too: an exported bundle is
    # meant to verify offline.
    if (
        copy is not None
        and from_drand is not None
        and copy.get("signature") != from_drand.signature.hex()
    ):
        raise Mismatch(
            f"{name}: the record's copy of drand's signature for round {round_} isn't drand's.", i
        )
    genuine = from_drand or (_signed_in_bundle(copy, round_) if copy is not None else None)
    if genuine is None:
        raise Mismatch(
            f"{name}: drand's round {round_} couldn't be confirmed, and the record's copy isn't"
            " signed by drand.",
            i,
        )
    sources.add("drand" if from_drand is not None else "bundle")
    if genuine.randomness.hex() != used or (copy or {}).get("randomness") != used:
        raise Mismatch(
            f"{name}: the random number used isn't drand's round {round_}.",
            i,
            Difference(
                label="Random number",
                published=_short_hex(used),
                rerun=_short_hex(genuine.randomness.hex()),
                note=f"drand's round {round_:,} is a different number, so this batch wasn't drawn"
                " with the random number it was locked in to.",
            ),
        )


# --- drand ----------------------------------------------------------------------------------


def _drand_beacons(batches: Sequence[Batch], transport: Transport) -> dict[int, Beacon]:
    """Drand's beacon for every round a batch was revealed with, from its relays, checked against
    drand's public key, asking for ``BEACONS_AT_ONCE`` rounds at a time as the audit page does.
    Rounds no relay answers for are left out; after a group in which one round failed on every
    relay, drand is taken to be out of reach and later rounds aren't asked for."""
    rounds: list[int] = []
    for batch in batches:
        round_ = batch.commitment["beaconRound"]
        if batch.sequence and isinstance(round_, int) and round_ not in rounds:
            rounds.append(round_)
    found: dict[int, Beacon] = {}
    with ThreadPoolExecutor(BEACONS_AT_ONCE) as pool:
        for start in range(0, len(rounds), BEACONS_AT_ONCE):
            group = rounds[start : start + BEACONS_AT_ONCE]
            answers = list(pool.map(lambda r: _from_relays(r, transport), group))
            found |= {r: b for r, b in zip(group, answers, strict=True) if b is not None}
            if None in answers:
                break
    return found


def _from_relays(round_: int, transport: Transport) -> Beacon | None:
    """The round from the first relay that serves a genuine copy. A relay can withhold a beacon,
    never forge one: a copy that doesn't verify, or an answer cut short, is passed over."""
    for relay in RELAYS:
        url = f"https://{relay}/{CHAIN_HASH}/public/{round_}"
        try:
            return parse_beacon(transport(url, RELAY_TIMEOUT_S), round_)
        except (OSError, ValueError, HTTPException, DrandError):
            continue
    return None


def _signed_in_bundle(copy: Mapping[str, Any], round_: int) -> Beacon | None:
    try:
        return verify_beacon(
            round_, bytes.fromhex(copy["signature"]), bytes.fromhex(copy["randomness"])
        )
    except (KeyError, TypeError, ValueError, BeaconSignatureInvalidError):
        return None


def _records_about(bundle: dict[str, Any], index: int) -> list[dict[str, Any]]:
    """The audit records about the ``index``-th commitment: its commit and everything up to the
    next commit (reveal, redraws, void). Batch numbers repeat after a void, so it's by
    position."""
    draws = _draw_records(bundle)
    commits = [at for at, record in enumerate(draws) if record["type"] == "draw.commit"]
    if index >= len(commits):
        return []
    end = commits[index + 1] if index + 1 < len(commits) else len(draws)
    return [r for r in draws[commits[index] : end] if r["type"] != "draw.disqualify"]


def _reveal_of(bundle: dict[str, Any], index: int) -> tuple[str, str] | None:
    """The ``index``-th batch's random number and when its reveal was logged, if it used one."""
    record = next((r for r in _records_about(bundle, index) if r["type"] == "draw.reveal"), None)
    if record is None:
        return None
    event = record["payload"].get("event")
    randomness = event.get("beaconRandomness") if isinstance(event, dict) else None
    return (randomness, record["at"]) if isinstance(randomness, str) else None


# --- helpers ------------------------------------------------------------------------------


def _sources(sources: set[str]) -> Sources:
    if len(sources) == 2:  # noqa: PLR2004 - both kinds
        return "mixed"
    if sources == {"drand"}:
        return "drand"
    return "bundle" if sources == {"bundle"} else "none"


def _ms(at: str) -> int:
    """Milliseconds since the epoch, as JavaScript's ``Date.parse`` gives them, for a time the
    shape check has passed."""
    moment = datetime.fromisoformat(at)
    delta = moment - datetime.fromtimestamp(0, moment.tzinfo)
    return (delta.days * 86_400 + delta.seconds) * 1000 + delta.microseconds // 1000


def _same_json(a: object, b: object) -> bool:
    try:
        return canonical_json(_null_free(a)) == canonical_json(_null_free(b))
    except CanonicalJSONError:
        return False


def _null_free(value: object) -> Any:
    """Canonical JSON refuses ``null``; for comparing, it's a value like any other."""
    if value is None:
        return {"\u0000null": True}
    if isinstance(value, list):
        return [_null_free(v) for v in value]
    if isinstance(value, dict):
        return {k: _null_free(v) for k, v in value.items()}
    return value


def _winners_difference(published: Sequence[str], replayed: Batch) -> Difference:
    """The first winner that differs, side by side."""
    longest = max(len(published), len(replayed.winners))
    k = next(
        (
            j
            for j in range(longest)
            if (published[j] if j < len(published) else None)
            != (replayed.winners[j] if j < len(replayed.winners) else None)
        ),
        0,
    )
    round_ = replayed.commitment["beaconRound"]
    return Difference(
        label=f"{_ordinal(k + 1)} winner of the batch",
        published=published[k] if k < len(published) else "none",
        rerun=replayed.winners[k] if k < len(replayed.winners) else "none",
        note=f"Same entry list and random number (quicknet #{round_:,}), different result, so"
        " the published winners don't follow from the draw.",
    )


def _ordinal(n: int) -> str:
    tens = n % 100
    suffix = "th" if 11 <= tens <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")  # noqa: PLR2004
    return f"{n}{suffix}"


def _short_hex(value: str) -> str:
    return f"{value[:8]}…{value[-4:]}" if len(value) > 12 else value  # noqa: PLR2004


def _name(batch: Batch) -> str:
    return f"Round {batch.round} · Batch {batch.batch}"


def _list(ids: Sequence[object]) -> str:
    return ", ".join(str(i) for i in ids) if ids else "none"


def _words(status: object) -> str:
    return {"COMMITTED": "locked in", "REVEALED": "drawn", "VOIDED": "voided"}.get(
        str(status), str(status)
    )
