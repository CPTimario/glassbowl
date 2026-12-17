"""glassbowl-verify against the shared bundle cases (``vectors/bundles``): the same verdicts as
the audit page's Verify button, which runs the same cases (``web/src/audit/cases.test.ts``)."""

import io
import json
from http.client import IncompleteRead
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator

from glassbowl_draw.drand import RELAYS
from glassbowl_verify.cli import INCONCLUSIVE, MISMATCH, OK, main
from glassbowl_verify.verify import (
    BEACONS_AT_ONCE,
    Transport,
    _drand_beacons,
    verify_bundle,
)

VECTORS = Path(__file__).resolve().parents[3] / "vectors"
BUNDLES = VECTORS / "bundles"
CASES: list[dict[str, Any]] = json.loads((BUNDLES / "cases.json").read_text("utf-8"))["cases"]


def load(name: str) -> Any:
    return json.loads((BUNDLES / name).read_text("utf-8"))


def _beacons() -> dict[int, dict[str, Any]]:
    """drand's genuine beacons: the ones in the real bundle."""
    return {b["beacon"]["round"]: b["beacon"] for b in load("real.json")["batches"] if b["beacon"]}


def relays(mode: str, asked: list[str] | None = None) -> Transport:
    """drand's relays, answering as the case says."""
    genuine = _beacons()
    first = min(genuine)

    def transport(url: str, timeout: float) -> bytes:
        if asked is not None:
            asked.append(url)
        round_ = int(url.rsplit("/", 1)[1])
        beacon = genuine.get(round_)
        if (
            mode == "down"
            or beacon is None
            or (mode == "first-only" and round_ != first)
            or (mode == "not-first" and round_ == first)
        ):
            raise OSError("unreachable")
        if mode == "truncated" and url.startswith(f"https://{RELAYS[0]}/"):
            raise IncompleteRead(json.dumps(beacon).encode()[:40])
        if mode == "forged":
            signature = beacon["signature"]
            beacon = beacon | {"signature": signature[:-1] + ("1" if signature[-1] == "0" else "0")}
        if mode == "wrong-round":
            beacon = next(b for r, b in genuine.items() if r != round_)
        return json.dumps(beacon).encode()

    return transport


def test_the_cases_match_their_schema() -> None:
    schema = json.loads((VECTORS / "schema" / "bundles" / "cases.schema.json").read_text("utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(schema).iter_errors(load("cases.json")))
    assert not errors, "\n".join(f"{list(e.path)}: {e.message}" for e in errors[:5])
    assert len({case["name"] for case in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_each_shared_case_gets_its_verdict(case: dict[str, Any]) -> None:
    verdict = verify_bundle(
        load(case["bundle"]), event_id=case.get("event"), transport=relays(case["drand"])
    )

    assert (verdict.ok, verdict.inconclusive, verdict.at) == (
        case["ok"],
        case["inconclusive"],
        case["at"],
    ), verdict.problem
    if "beacons" in case:
        assert verdict.beacons == case["beacons"]
    assert (verdict.problem is None) == case["ok"]


def test_a_real_bundle_is_summarised_with_its_head() -> None:
    bundle = load("real.json")
    verdict = verify_bundle(bundle, transport=relays("up"))
    assert verdict.summary.batches == len(bundle["batches"])
    assert verdict.upto == bundle["upto"]
    assert verdict.head == bundle["audit"][-1]["hash"]
    assert verdict.checked == [
        "Round 1 · Batch 1",
        "Round 2 · Batch 1",
        "Round 2 · Batch 2",
        "Round 2 · Batch 2",
    ]


def test_problems_say_what_differs_in_plain_words() -> None:
    entry = verify_bundle(load("entry-altered.json"), transport=relays("up"))
    assert entry.problem == "Entry E-0005 doesn't match its fingerprint."
    winners = verify_bundle(load("redraw-rewritten.json"), transport=relays("up"))
    assert winners.problem is not None
    assert winners.problem.startswith("Round 2 · Batch 1: the published winners are ")
    assert winners.difference is not None
    assert winners.difference.label.endswith("winner of the batch")


def test_drand_out_of_reach_leaves_the_bundles_copies() -> None:
    verdict = verify_bundle(load("real.json"), transport=relays("down"))
    assert (verdict.ok, verdict.beacons) == (True, "bundle")


def test_once_drand_is_out_of_reach_later_groups_arent_asked_for() -> None:
    asked: list[str] = []
    batches = [
        SimpleNamespace(commitment={"beaconRound": 100 + n}, sequence=["E-0001"]) for n in range(6)
    ]
    found = _drand_beacons(cast(Any, batches), relays("down", asked))
    assert found == {}
    assert {int(url.rsplit("/", 1)[1]) for url in asked} == set(range(100, 100 + BEACONS_AT_ONCE))


def test_offline_checks_the_bundles_signatures_without_asking_drand() -> None:
    verdict = verify_bundle(load("real.json"), transport=None)
    assert (verdict.ok, verdict.beacons) == (True, "bundle")


def test_an_unexpected_error_is_inconclusive_not_a_mismatch() -> None:
    def broken(url: str, timeout: float) -> bytes:
        raise MemoryError("out of memory")

    verdict = verify_bundle(load("real.json"), transport=broken)
    assert (verdict.ok, verdict.inconclusive) == (False, True)


# The command.


def run(*args: str, mode: str = "up") -> tuple[int, str]:
    out = io.StringIO()
    code = main(list(args), transport=relays(mode), out=out)
    return code, out.getvalue()


def test_the_command_says_checked_and_exits_0() -> None:
    code, text = run(str(BUNDLES / "real.json"))
    assert code == OK
    assert text.startswith("✓ Checked: 4 batches, ")
    assert "every random number fetched from drand" in text
    assert load("real.json")["audit"][-1]["hash"] in text


def test_a_mismatch_exits_1_and_says_what() -> None:
    code, text = run(str(BUNDLES / "beacon-forged.json"))
    assert code == MISMATCH
    assert "✗ Doesn't match: Round 2 · Batch 2: the random number used isn't drand's" in text
    assert "Random number: published abababab…abab" in text


def test_the_event_can_be_named() -> None:
    bundle = load("real.json")
    assert run(str(BUNDLES / "real.json"), "--event", bundle["event"])[0] == OK
    code, text = run(str(BUNDLES / "real.json"), "--event", "someone-else")
    assert code == MISMATCH
    assert "different event" in text


def test_offline_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    code, text = run(str(BUNDLES / "real.json"), "--offline", "--json", mode="down")
    assert code == OK
    verdict = json.loads(text)
    assert (verdict["ok"], verdict["beacons"]) == (True, "bundle")


def test_unreadable_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(str(tmp_path / "missing.json"))[0] == INCONCLUSIVE
    junk = tmp_path / "junk.json"
    junk.write_text("not json")
    assert run(str(junk))[0] == MISMATCH
    assert "isn't a bundle" in capsys.readouterr().err
