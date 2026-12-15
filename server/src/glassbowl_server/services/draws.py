"""Rounds and drawing batches: everything up to the commitment. ``draws/resolver.py`` reveals."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_draw.canonical import CanonicalValue
from glassbowl_draw.drand import DrandError, round_at, round_time
from glassbowl_draw.raffle import Batch, BatchStatus, Commit, PriorWinners, ReplayError
from glassbowl_server.clock import Clock
from glassbowl_server.config import Settings
from glassbowl_server.draws.beacons import BeaconSource
from glassbowl_server.draws.log import draw_events, event_json, replay_draws, replay_entries
from glassbowl_server.errors import (
    BeaconRoundAlreadyPastError,
    BeaconUnavailableError,
    ConflictError,
    DrawRuleError,
    NotFoundError,
)
from glassbowl_server.models import PendingBatch, Round
from glassbowl_server.repositories.draws import PendingBatchRepository, RoundRepository
from glassbowl_server.repositories.entries import EntryRepository
from glassbowl_server.services.events import EventService
from glassbowl_server.services.permissions import Action


@dataclass(frozen=True)
class RoundSettings:
    prize: str
    winners: int
    batch_size: int
    alternates: int
    prior_winners: PriorWinners
    live_view: bool

    def audit_payload(self, number: int) -> dict[str, CanonicalValue]:
        return {
            "round": number,
            "prize": self.prize,
            "winners": self.winners,
            "batchSize": self.batch_size,
            "alternates": self.alternates,
            "priorWinners": str(self.prior_winners),
            "liveView": self.live_view,
        }


@dataclass(frozen=True)
class RoundState:
    round: Round
    batches: list[Batch]
    """This round's batches, voided ones included, in commit order."""
    drawn: int
    """Winners drawn so far in batches that count."""
    labels: dict[str, str]
    """Display label for each entry ID that appears in ``batches``."""


def _due_at(beacon_round: int) -> datetime:
    return datetime.fromtimestamp(round_time(beacon_round), UTC)


def _drawn(batches: list[Batch], number: int) -> int:
    return sum(len(b.winners) for b in batches if b.round == number and b.counts)


@dataclass(frozen=True)
class Drand:
    """drand as the draw service needs it: where beacons come from, and who to tell that a batch
    is waiting for one (the resolver, which is otherwise idle)."""

    beacons: BeaconSource
    on_commit: Callable[[], None]


class DrawService:
    def __init__(
        self,
        session: AsyncSession,
        events: EventService,
        clock: Clock,
        settings: Settings,
        drand: Drand,
    ) -> None:
        self.session = session
        self.events = events
        self.clock = clock
        self.settings = settings
        self.drand = drand
        self.pending = PendingBatchRepository(session)

    # --- rounds ---------------------------------------------------------------------------

    async def rounds(self, event_id: uuid.UUID) -> list[Round]:
        await self.events.authorize(event_id, Action.VIEW)
        return await RoundRepository(self.session, event_id).all()

    async def add_round(self, event_id: uuid.UUID, settings: RoundSettings) -> Round:
        await self.events.authorize(event_id, Action.CONFIGURE_ROUNDS)
        await EntryRepository(self.session, event_id).lock_event()
        rounds = RoundRepository(self.session, event_id)
        number = await rounds.next_number()
        round_ = Round(event_id=event_id, number=number, **self._columns(settings))
        await rounds.add(round_)
        await self._log("round.configured", event_id, settings.audit_payload(number))
        await self.session.commit()
        return round_

    async def update_round(
        self, event_id: uuid.UUID, number: int, settings: RoundSettings
    ) -> Round:
        """Change a round's settings; refused once its first batch is committed."""
        await self.events.authorize(event_id, Action.CONFIGURE_ROUNDS)
        await EntryRepository(self.session, event_id).lock_event()
        round_ = await self._round(event_id, number)
        events = await draw_events(self.events.audit(event_id))
        if any(e["type"] == "commit" and e["round"] == number for e in events):
            raise ConflictError(f"round {number} has started; its settings are fixed")
        for column, value in self._columns(settings).items():
            setattr(round_, column, value)
        await self._log("round.configured", event_id, settings.audit_payload(number))
        await self.session.commit()
        return round_

    @staticmethod
    def _columns(settings: RoundSettings) -> dict[str, object]:
        return {
            "prize": settings.prize,
            "winners": settings.winners,
            "batch_size": settings.batch_size,
            "alternates": settings.alternates,
            "prior_winners": str(settings.prior_winners),
            "live_view": settings.live_view,
        }

    async def _round(self, event_id: uuid.UUID, number: int) -> Round:
        round_ = await RoundRepository(self.session, event_id).get(number)
        if round_ is None:
            raise NotFoundError(f"there's no round {number}")
        return round_

    async def _log(
        self, type_: str, event_id: uuid.UUID, payload: dict[str, CanonicalValue]
    ) -> None:
        await self.events.audit(event_id).append(type_, payload, self.clock())

    # --- drawing ---------------------------------------------------------------------------

    async def round_state(self, event_id: uuid.UUID, number: int) -> RoundState:
        await self.events.authorize(event_id, Action.VIEW)
        round_ = await self._round(event_id, number)
        entry_rows = await EntryRepository(self.session, event_id).for_replay()
        batches = replay_draws(
            event_id, replay_entries(entry_rows), await draw_events(self.events.audit(event_id))
        )
        mine = [b for b in batches if b.round == number]
        shown = {i for b in mine for i in [*b.sequence, *b.winners]}
        labels = {r.public_id: r.label or r.public_id for r in entry_rows if r.public_id in shown}
        return RoundState(round_, mine, _drawn(batches, number), labels)

    async def draw_batch(self, event_id: uuid.UUID, number: int) -> Batch:
        """Commit the round's next batch to a drand round ``beacon_lead`` ahead. The resolver
        reveals it once that round is published.

        The round is picked from this server's clock but checked against the newest round drand
        has published, so a slow clock can't commit to a beacon anyone may already know."""
        await self.events.authorize(event_id, Action.DRAW)
        latest = await self._latest_beacon_round()  # before the lock: it's a network call
        entries = EntryRepository(self.session, event_id)
        event = await entries.lock_event()  # draws for one event happen one at a time
        if event.frozen_at is None:
            raise ConflictError("freeze the entry list before drawing")
        round_ = await self._round(event_id, number)
        if await self.pending.for_event(event_id) is not None:
            raise ConflictError("the previous batch is still waiting for its beacon")

        entry_rows = await entries.for_replay()
        logged = await draw_events(self.events.audit(event_id))
        batches = replay_draws(event_id, replay_entries(entry_rows), logged)
        await self._require_earlier_rounds_finished(event_id, number, batches)
        remaining = round_.winners - _drawn(batches, number)
        if remaining <= 0:
            raise ConflictError(f"round {number} has all its {round_.winners} winners")
        in_round = sum(1 for b in batches if b.round == number and b.counts)

        now = self.clock()
        beacon_round = round_at((now + self.settings.beacon_lead).timestamp())
        if batches:
            previous = batches[-1].commitment["beaconRound"]
            assert isinstance(previous, int)
            beacon_round = max(beacon_round, previous + 1)
        if beacon_round <= latest:
            raise BeaconRoundAlreadyPastError(
                f"drand has already published round {latest}, so round {beacon_round} can't be"
                " committed to; check the server's clock"
            )

        commit = Commit(
            round=number,
            batch=in_round + 1,
            batch_size=min(round_.batch_size, remaining),
            alternates=round_.alternates,
            prior_winners=PriorWinners(round_.prior_winners),
            beacon_round=beacon_round,
        )
        try:
            batch = replay_draws(
                event_id, replay_entries(entry_rows), [*logged, event_json(commit)]
            )[-1]
        except ReplayError as error:
            raise DrawRuleError(str(error), {"rule": str(error.code)}) from None
        assert batch.status is BatchStatus.COMMITTED

        payload: dict[str, CanonicalValue] = {
            "event": event_json(commit),
            "commitmentHash": batch.commitment_hash.hex(),
        }
        await self._log("draw.commit", event_id, payload)
        await self.pending.add(
            PendingBatch(
                event_id=event_id,
                round=commit.round,
                batch=commit.batch,
                beacon_round=beacon_round,
                due_at=_due_at(beacon_round),
            )
        )
        await self.session.commit()
        self.drand.on_commit()
        return batch

    async def _latest_beacon_round(self) -> int:
        try:
            return await self.drand.beacons.latest_round()
        except DrandError as error:
            raise BeaconUnavailableError(
                "drand can't be reached, so a batch can't be committed; try again shortly"
            ) from error

    async def _require_earlier_rounds_finished(
        self, event_id: uuid.UUID, number: int, batches: list[Batch]
    ) -> None:
        """Rounds are drawn in order: who an earlier round excludes depends on its winners."""
        for earlier in await RoundRepository(self.session, event_id).all():
            if earlier.number >= number:
                break
            if _drawn(batches, earlier.number) < earlier.winners:
                raise ConflictError(f"finish round {earlier.number} before drawing round {number}")
