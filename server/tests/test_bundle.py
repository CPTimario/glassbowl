"""The audit bundle: it replays and verifies offline, and carries no private column value."""

import uuid
from datetime import datetime
from typing import Any

import pytest
from drawing import add_round, at, draw, frozen_event, resolve, revealed
from fakes import FakeBeacons, FakeClock, SignIn
from fastapi.testclient import TestClient

from glassbowl_draw import ALGORITHM
from glassbowl_draw.merkle import entry_leaf_from_hash, leaf_hash, merkle_root
from glassbowl_draw.raffle import Entry, replay_json
from glassbowl_server.audit.chain import AuditRecord, verify_chain

pytestmark = pytest.mark.db

PRIVATE = [
    ("Marguerite Okonkwo-Lindqvist", "marguerite.private@example.org", "+44 7700 900123", "T-41"),
    ("Bartholomew Szczepański", "bart.secret@example.net", "+1 202 555 0147", "T-17"),
    ("Ingrid Þórsdóttir", "ingrid.hidden@example.com", "+354 555 0199", "T-08"),
    ("Kwame Asante-Boateng", "kwame.quiet@example.org", "+233 20 555 0101", "T-23"),
    ("Yuki Tanaka", "yuki.unlisted@example.jp", "+81 90 5555 0123", "T-02"),
]


def _bundle(client: TestClient, event_id: str) -> dict[str, Any]:
    response = client.get(f"/public/events/{event_id}/bundle")  # follows the redirect
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    bundle: dict[str, Any] = response.json()
    return bundle


def _records(bundle: dict[str, Any]) -> list[AuditRecord]:
    event_id = uuid.UUID(bundle["event"])
    return [
        AuditRecord(
            event_id=event_id,
            seq=r["seq"],
            type=r["type"],
            at=datetime.fromisoformat(r["at"]),
            payload=r["payload"],
            prev_hash=bytes.fromhex(r["prevHash"]),
            hash=bytes.fromhex(r["hash"]),
        )
        for r in bundle["audit"]
    ]


def test_the_bundle_replays_to_the_same_winners_and_its_chain_verifies(
    sign_in: SignIn, client: TestClient, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = frozen_event(ada)
    add_round(ada, event_id, winners=4, batch_size=2)
    add_round(ada, event_id, winners=1, batch_size=1)
    first = revealed(ada, clock, beacons, event_id)
    redraw = f"/events/{event_id}/rounds/1/batches/1/redraws"
    ada.post(redraw, json={"entry_id": first["winners"][0]["id"], "reason": "no-show"})
    revealed(ada, clock, beacons, event_id)
    ada.post(f"/events/{event_id}/rounds/1/batches/2/void", json={"reason": "wrong prize"})
    revealed(ada, clock, beacons, event_id)
    revealed(ada, clock, beacons, event_id, 2)

    bundle = _bundle(client, event_id)  # no account needed
    assert (bundle["format"], bundle["algorithm"]) == ("glassbowl-bundle/v1", ALGORITHM)

    # The frozen list commits to the logged pool root.
    listed = bundle["entries"]["list"]
    leaves = [entry_leaf_from_hash(e["id"], e["privateHash"]) for e in listed]
    assert [leaf_hash(leaf).hex() for leaf in leaves] == [e["leafHash"] for e in listed]
    assert merkle_root(leaves).hex() == bundle["entries"]["poolRoot"]

    # Replaying its draw events with glassbowl-draw gives its batches, which are the server's.
    entries = [Entry(e["id"], private_hash=e["privateHash"]) for e in listed]
    replayed = replay_json(bundle["raffleId"], entries, bundle["draws"])
    assert [b.winners for b in replayed] == [b["winners"] for b in bundle["batches"]]
    assert [b.commitment_hash.hex() for b in replayed] == [
        b["commitmentHash"] for b in bundle["batches"]
    ]
    served = [
        [w["id"] for w in b["winners"]]
        for n in (1, 2)
        for b in ada.get(f"/events/{event_id}/rounds/{n}").json()["batches"]
    ]
    assert served == [b["winners"] for b in bundle["batches"]]
    assert [b["status"] for b in bundle["batches"]] == [
        "REVEALED",
        "VOIDED",
        "REVEALED",
        "REVEALED",
    ]
    assert bundle["batches"][0]["replacements"][0]["reason"] == "no-show"
    assert all(b["beacon"]["signature"] for b in bundle["batches"])

    # The audit records form an unbroken chain up to the bundle's last record.
    head = verify_chain(uuid.UUID(event_id), _records(bundle))
    assert head.seq == bundle["upto"] == len(bundle["audit"])
    assert head.hash.hex() == ada.get(f"/events/{event_id}/audit/head").json()["hash"]


def test_no_private_column_value_appears_in_the_bundle(
    sign_in: SignIn, client: TestClient, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Gala"}).json()["id"]
    lines = ["name,email,phone,table", *(",".join(row) for row in PRIVATE)]
    response = ada.post(
        f"/events/{event_id}/entries/import",
        files={"file": ("list.csv", "\n".join(lines).encode())},
        data={"label_column": "name"},
    )
    assert response.status_code == 200, response.text
    assert ada.post(f"/events/{event_id}/entries/freeze").status_code == 200
    add_round(ada, event_id, winners=2, batch_size=2)
    revealed(ada, clock, beacons, event_id)

    text = client.get(f"/public/events/{event_id}/bundle").text
    for value in (v for row in PRIVATE for v in row):
        assert value not in text
    bundle = client.get(f"/public/events/{event_id}/bundle").json()
    assert [e["id"] for e in bundle["entries"]["list"]] == [f"GB-{n:04}" for n in range(1, 6)]
    assert set(bundle["entries"]["list"][0]) == {"id", "privateHash", "leafHash"}

    # The audit page's list and details carry no private value either, and the list is the
    # bundle's, byte for byte.
    listed = client.get(f"/public/events/{event_id}/entries")
    assert listed.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert listed.json() == bundle["entries"]["list"]
    about = client.get(f"/public/events/{event_id}").text
    for value in (v for row in PRIVATE for v in row):
        assert value not in listed.text
        assert value not in about


def test_a_live_off_round_cuts_the_bundle_until_it_ends(
    sign_in: SignIn, client: TestClient, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = frozen_event(ada)
    add_round(ada, event_id, winners=2, batch_size=1, live_view=False)
    revealed(ada, clock, beacons, event_id)  # held back from the public
    latest = client.get(f"/public/events/{event_id}/bundle", follow_redirects=False)
    assert latest.status_code == 307 and latest.headers["cache-control"] == "no-cache"
    held_url = latest.headers["location"]
    held = client.get(held_url)
    assert [b["status"] for b in held.json()["batches"]] == ["COMMITTED"]
    assert not any(r["type"] == "draw.reveal" for r in held.json()["audit"])
    upto = held.json()["upto"]
    beyond = client.get(f"/public/events/{event_id}/bundles/{upto + 1}")
    assert beyond.status_code == 404 and beyond.headers["cache-control"] == "no-store"

    second = draw(ada, event_id)
    clock.now = at(second["beacon_round"])
    beacons.publish(second["beacon_round"], bytes(32))
    assert resolve(ada) == 1  # the round ends: everything is published
    ended = _bundle(client, event_id)
    assert [b["status"] for b in ended["batches"]] == ["REVEALED", "REVEALED"]
    assert ended["upto"] > upto
    client.app.state.bundles.clear()  # type: ignore[attr-defined]  # rebuilt, not cached
    assert client.get(held_url).content == held.content  # an earlier bundle never changes
    assert client.get(f"/public/events/{uuid.uuid4()}/bundle").status_code == 404


def test_an_unfrozen_event_has_a_bundle_of_its_audit_log(
    client: TestClient, sign_in: SignIn
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Fair"}).json()["id"]
    bundle = _bundle(client, event_id)
    assert (bundle["entries"], bundle["draws"], bundle["batches"]) == (None, [], [])
    assert [r["type"] for r in bundle["audit"]] == ["event.created"]


def test_a_bundle_from_before_the_freeze_is_rebuilt_byte_for_byte(
    client: TestClient, sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Fair"}).json()["id"]
    early = client.get(f"/public/events/{event_id}/bundles/1")
    assert early.status_code == 200 and early.json()["entries"] is None
    for bad in (0, -1):
        missing = client.get(f"/public/events/{event_id}/bundles/{bad}")
        assert missing.status_code in {404, 422}
        assert missing.headers["cache-control"] == "no-store"

    ada.post(f"/events/{event_id}/entries/paste", json={"text": "Ada\nBob\nCy\nDee"})
    ada.post(f"/events/{event_id}/entries/freeze")
    add_round(ada, event_id, winners=1, batch_size=1)
    revealed(ada, clock, beacons, event_id)
    client.app.state.bundles.clear()  # type: ignore[attr-defined]
    assert client.get(f"/public/events/{event_id}/bundles/1").content == early.content


def test_redraws_and_voids_in_a_live_off_round_are_held_then_bundled_in_full(
    sign_in: SignIn, client: TestClient, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = frozen_event(ada)
    add_round(ada, event_id, winners=2, batch_size=1, live_view=False)
    first = revealed(ada, clock, beacons, event_id)
    url = f"/events/{event_id}/rounds/1/batches/1"
    ada.post(f"{url}/redraws", json={"entry_id": first["winners"][0]["id"], "reason": "no-show"})
    ada.post(f"{url}/void", json={"reason": "wrong prize"})
    held = _bundle(client, event_id)
    assert [r["type"] for r in held["audit"] if r["type"].startswith("draw.")] == ["draw.commit"]

    revealed(ada, clock, beacons, event_id)
    revealed(ada, clock, beacons, event_id)  # two winners: the round ends
    ended = _bundle(client, event_id)
    kinds = [r["type"] for r in ended["audit"] if r["type"].startswith("draw.")]
    assert kinds[:4] == ["draw.commit", "draw.reveal", "draw.redraw", "draw.void"]
    assert [b["status"] for b in ended["batches"]] == ["VOIDED", "REVEALED", "REVEALED"]
    entries = [Entry(e["id"], private_hash=e["privateHash"]) for e in ended["entries"]["list"]]
    replayed = replay_json(ended["raffleId"], entries, ended["draws"])
    assert [b.winners for b in replayed] == [b["winners"] for b in ended["batches"]]
