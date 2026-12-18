"""Whether an event is finished, read from its draw log without a replay."""

from typing import Any

from glassbowl_server.services.draws import _drawn_from_log


def _commit(number: int, batch: int, size: int) -> dict[str, Any]:
    return {"type": "commit", "round": number, "batch": batch, "batchSize": size}


def test_winners_per_round_come_from_the_log_without_a_replay() -> None:
    logged = [
        _commit(1, 1, 3),
        {"type": "reveal", "round": 1, "batch": 1},
        _commit(1, 2, 3),
        {"type": "reveal", "round": 1, "batch": 2},
        {"type": "void", "round": 1, "batch": 2},  # voided after its reveal: it no longer counts
        _commit(2, 1, 1),
        {"type": "void", "round": 2, "batch": 1},  # set aside before its beacon
        _commit(2, 1, 1),
        {"type": "reveal", "round": 2, "batch": 1},
    ]
    assert _drawn_from_log(logged) == {1: 3, 2: 1}
    assert _drawn_from_log([*logged, _commit(1, 2, 3)]) is None  # waiting for its beacon
