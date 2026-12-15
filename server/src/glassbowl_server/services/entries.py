"""Importing an event's entry list and freezing it."""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_draw.canonical import CanonicalValue
from glassbowl_draw.merkle import entry_leaf_from_hash, merkle_root
from glassbowl_server.clock import Clock
from glassbowl_server.entries import parsing
from glassbowl_server.entries.parsing import ParsedEntry, SourceFormat, Table
from glassbowl_server.errors import ConflictError
from glassbowl_server.models import Entry
from glassbowl_server.repositories.entries import EntryRepository
from glassbowl_server.services.events import EventService
from glassbowl_server.services.permissions import Action

PREVIEW_ROWS = 5


@dataclass(frozen=True)
class Inspection:
    """What an upload holds, so the organiser can pick the sheet and the ID and label columns."""

    format: SourceFormat
    rows: int
    headers: list[str]
    preview: list[list[str]]
    sheets: list[str]
    sheet: str | None


@dataclass(frozen=True)
class ColumnChoice:
    """For CSV and Excel: which sheet, which column holds public IDs (none: assign them) and which
    holds display labels (none: show the ID). Ignored for TXT."""

    id_column: str | None = None
    label_column: str | None = None
    sheet: str | None = None


@dataclass(frozen=True)
class ImportSummary:
    format: SourceFormat
    count: int
    auto_ids: bool


@dataclass(frozen=True)
class Freeze:
    count: int
    pool_root: bytes


@dataclass(frozen=True)
class EntryPage:
    total: int
    frozen: bool
    entries: list[Entry]


class EntryService:
    def __init__(self, session: AsyncSession, events: EventService, clock: Clock) -> None:
        self.session = session
        self.events = events
        self.clock = clock

    def _entries(self, event_id: uuid.UUID) -> EntryRepository:
        return EntryRepository(self.session, event_id)

    async def inspect(
        self, event_id: uuid.UUID, filename: str, data: bytes, sheet: str | None
    ) -> Inspection:
        """Read an upload without storing anything."""
        await self.events.authorize(event_id, Action.EDIT_EVENT)
        source = parsing.format_for(filename)
        if source is SourceFormat.TXT:
            lines = parsing.read_txt(data)
            preview = [[line] for _, line in lines[:PREVIEW_ROWS]]
            return Inspection(source, len(lines), [], preview, [], None)
        table = self._read_table(source, data, sheet)
        preview = [cells for _, cells in table.rows[:PREVIEW_ROWS]]
        return Inspection(
            source, len(table.rows), table.headers, preview, table.sheets, table.sheet
        )

    async def import_file(
        self,
        event_id: uuid.UUID,
        filename: str,
        data: bytes,
        choice: ColumnChoice,
    ) -> ImportSummary:
        await self.events.authorize(event_id, Action.EDIT_EVENT)
        source = parsing.format_for(filename)
        if source is SourceFormat.TXT:
            entries = parsing.entries_from_lines(parsing.read_txt(data))
            auto_ids = True
        else:
            table = self._read_table(source, data, choice.sheet)
            entries = parsing.entries_from_table(
                table, id_column=choice.id_column, label_column=choice.label_column
            )
            auto_ids = choice.id_column is None
        return await self._replace(event_id, source, entries, auto_ids)

    async def import_paste(self, event_id: uuid.UUID, text: str) -> ImportSummary:
        await self.events.authorize(event_id, Action.EDIT_EVENT)
        lines = parsing.read_lines(text, limit=parsing.PASTE_LINE_LIMIT)
        entries = parsing.entries_from_lines(lines)
        return await self._replace(event_id, SourceFormat.PASTE, entries, auto_ids=True)

    @staticmethod
    def _read_table(source: SourceFormat, data: bytes, sheet: str | None) -> Table:
        return (
            parsing.read_xlsx(data, sheet)
            if source is SourceFormat.XLSX
            else parsing.read_csv(data)
        )

    async def _replace(
        self,
        event_id: uuid.UUID,
        source: SourceFormat,
        entries: list[ParsedEntry],
        auto_ids: bool,
    ) -> ImportSummary:
        repository = self._entries(event_id)
        event = await repository.lock_event()
        if event.frozen_at is not None:
            raise ConflictError("the entry list is frozen and can't be replaced")
        await repository.replace(entries)
        payload: dict[str, CanonicalValue] = {
            "source": source.value,
            "count": len(entries),
            "autoIds": auto_ids,
        }
        await self.events.audit(event_id).append("entries.imported", payload, self.clock())
        await self.session.commit()
        return ImportSummary(source, len(entries), auto_ids)

    async def page(self, event_id: uuid.UUID, offset: int, limit: int) -> EntryPage:
        view = await self.events.authorize(event_id, Action.VIEW)
        repository = self._entries(event_id)
        total = await repository.count()
        entries = await repository.page(offset, limit)
        return EntryPage(total, view.event.frozen_at is not None, entries)

    async def id_to_row(self, event_id: uuid.UUID) -> list[Entry]:
        """Every entry in list order, for the organiser to tell entrants their IDs."""
        await self.events.authorize(event_id, Action.EDIT_EVENT)
        return await self._entries(event_id).all()

    async def freeze(self, event_id: uuid.UUID) -> Freeze:
        """Fix the list's IDs and order for good, and log its Merkle root."""
        await self.events.authorize(event_id, Action.EDIT_EVENT)
        repository = self._entries(event_id)
        event = await repository.lock_event()
        if event.frozen_at is not None:
            raise ConflictError("the entry list is already frozen")
        entries = await repository.all()
        if not entries:
            raise ConflictError("there are no entries to freeze; import a list first")
        root = merkle_root([entry_leaf_from_hash(e.public_id, e.private_hash) for e in entries])
        now = self.clock()
        await repository.freeze(now, root)
        payload: dict[str, CanonicalValue] = {"count": len(entries), "poolRoot": root.hex()}
        await self.events.audit(event_id).append("entries.frozen", payload, now)
        await self.session.commit()
        return Freeze(len(entries), root)
