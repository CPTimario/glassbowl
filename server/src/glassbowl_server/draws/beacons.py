"""Where the server gets drand beacons from: the live relays, or a fake in tests."""

import asyncio
import logging
from collections.abc import Callable, Sequence
from typing import Protocol

from glassbowl_draw.drand import (
    RELAYS,
    Beacon,
    BeaconSignatureInvalidError,
    BeaconUnavailableError,
    DrandClient,
)

logger = logging.getLogger(__name__)


class BeaconSource(Protocol):
    async def fetch(self, round_: int) -> Beacon:
        """A verified beacon. Raises ``BeaconUnavailableError`` if no relay has it yet and
        ``BeaconSignatureInvalidError`` if relays served only forged ones."""
        ...

    async def latest_round(self) -> int:
        """The newest round drand has published, verified. Raises like :meth:`fetch`."""
        ...


class DrandBeaconSource:
    """Live quicknet relays, each with its own client, so that one relay serving a forged beacon
    is logged and skipped rather than ending the attempt: the others may still serve the genuine
    one. The whole attempt takes at most about ``attempt_seconds``; the resolver calls again on
    its next pass and voids the batch only once ``beacon_unavailable_after`` is up."""

    def __init__(self, attempt_seconds: float = 10.0, relays: Sequence[str] = RELAYS) -> None:
        per_relay = attempt_seconds / len(relays)
        self.clients = {
            relay: DrandClient((relay,), give_up_after=per_relay, retry_pause=0.5)
            for relay in relays
        }

    async def fetch(self, round_: int) -> Beacon:
        return await asyncio.to_thread(self._first, lambda c: c.fetch(round_), f"round {round_}")

    async def latest_round(self) -> int:
        beacon = await asyncio.to_thread(self._first, DrandClient.latest, "the latest round")
        return beacon.round

    def _first(self, get: Callable[[DrandClient], Beacon], what: str) -> Beacon:
        forged: list[str] = []
        for relay, client in self.clients.items():
            try:
                return get(client)
            except BeaconSignatureInvalidError as error:
                logger.error("relay %s served a forged beacon for %s: %s", relay, what, error)
                forged.append(relay)
            except BeaconUnavailableError:
                continue
        if forged:
            raise BeaconSignatureInvalidError(f"{what}: only forged beacons, from {forged}")
        raise BeaconUnavailableError(f"{what}: no relay served it")
