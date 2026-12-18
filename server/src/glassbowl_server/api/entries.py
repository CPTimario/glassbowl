"""Entry list routes: inspect an upload, import a file or a paste, list, export, freeze, and
delete the private columns early."""

import csv
import io
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from glassbowl_server.api.deps import ClockDep, EventServiceDep, UploadLimit
from glassbowl_server.db import SessionDep
from glassbowl_server.entries.parsing import MAX_FILE_BYTES, SourceFormat
from glassbowl_server.entries.preparing import ColumnChoice
from glassbowl_server.errors import InvalidInputError
from glassbowl_server.models import Entry
from glassbowl_server.services.entries import EntryService

router = APIRouter(tags=["entries"])


def get_entry_service(
    session: SessionDep, events: EventServiceDep, clock: ClockDep
) -> EntryService:
    return EntryService(session, events, clock)


EntryServiceDep = Annotated[EntryService, Depends(get_entry_service)]
OptionalForm = Annotated[str | None, Form()]


async def _read(upload: UploadFile) -> tuple[str, bytes]:
    data = await upload.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise InvalidInputError(f"files can be at most {MAX_FILE_BYTES // (1024 * 1024)} MB")
    return upload.filename or "", data


class InspectionOut(BaseModel):
    format: SourceFormat
    rows: int
    headers: list[str]
    preview: list[list[str]]
    """The first rows, private columns included: only the owner and operators can inspect."""
    sheets: list[str]
    sheet: str | None


class ColumnsForm(BaseModel):
    """Form fields sent with a CSV or Excel upload; empty means not chosen."""

    id_column: str | None = None
    label_column: str | None = None
    sheet: str | None = None


class ImportOut(BaseModel):
    format: SourceFormat
    count: int
    auto_ids: bool


class PasteIn(BaseModel):
    text: str


class EntryOut(BaseModel):
    position: int
    id: str
    label: str
    """The display label, or the ID when the list has none."""
    row: int
    private_hash: str
    """SHA-256 of the private columns as in the Merkle leaf, so the pool root can be checked."""

    @classmethod
    def of(cls, entry: Entry) -> "EntryOut":
        return cls(
            position=entry.position,
            id=entry.public_id,
            label=entry.label or entry.public_id,
            row=entry.source_row,
            private_hash=entry.private_hash,
        )


class EntryPageOut(BaseModel):
    total: int
    frozen: bool
    entries: list[EntryOut]


class FreezeOut(BaseModel):
    count: int
    pool_root: str


@router.post("/events/{event_id}/entries/inspect", dependencies=[UploadLimit])
async def inspect_upload(
    event_id: uuid.UUID,
    entries: EntryServiceDep,
    file: Annotated[UploadFile, File()],
    sheet: OptionalForm = None,
) -> InspectionOut:
    filename, data = await _read(file)
    found = await entries.inspect(event_id, filename, data, sheet)
    return InspectionOut(**found.__dict__)


@router.post("/events/{event_id}/entries/import", dependencies=[UploadLimit])
async def import_upload(
    event_id: uuid.UUID,
    entries: EntryServiceDep,
    file: Annotated[UploadFile, File()],
    columns: Annotated[ColumnsForm, Form()],
) -> ImportOut:
    filename, data = await _read(file)
    choice = ColumnChoice(
        columns.id_column or None, columns.label_column or None, columns.sheet or None
    )
    summary = await entries.import_file(event_id, filename, data, choice)
    return ImportOut(format=summary.format, count=summary.count, auto_ids=summary.auto_ids)


@router.post("/events/{event_id}/entries/paste", dependencies=[UploadLimit])
async def import_paste(event_id: uuid.UUID, body: PasteIn, entries: EntryServiceDep) -> ImportOut:
    summary = await entries.import_paste(event_id, body.text)
    return ImportOut(format=summary.format, count=summary.count, auto_ids=summary.auto_ids)


@router.get("/events/{event_id}/entries")
async def list_entries(
    event_id: uuid.UUID,
    entries: EntryServiceDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> EntryPageOut:
    """Entries in list order. ``q`` keeps those whose ID or display label contains it."""
    page = await entries.page(event_id, offset, limit, (q or "").strip() or None)
    return EntryPageOut(
        total=page.total, frozen=page.frozen, entries=[EntryOut.of(e) for e in page.entries]
    )


def _spreadsheet_safe(value: str) -> str:
    """Stop a spreadsheet from running a cell as a formula (CSV injection)."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@router.get("/events/{event_id}/entries/export.csv")
async def export_ids(event_id: uuid.UUID, entries: EntryServiceDep) -> Response:
    """ID-to-row export: which public ID each row of the organiser's file got."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "row", "label"])
    for entry in await entries.id_to_row(event_id):
        writer.writerow(
            [
                _spreadsheet_safe(entry.public_id),
                entry.source_row,
                _spreadsheet_safe(entry.label or ""),
            ]
        )
    headers = {"Content-Disposition": 'attachment; filename="entry-ids.csv"'}
    return Response(buffer.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


@router.post("/events/{event_id}/entries/freeze")
async def freeze(event_id: uuid.UUID, entries: EntryServiceDep) -> FreezeOut:
    frozen = await entries.freeze(event_id)
    return FreezeOut(count=frozen.count, pool_root=frozen.pool_root.hex())


class PrivateDeletedOut(BaseModel):
    entries: int
    """How many entries had private columns to delete."""


@router.delete("/events/{event_id}/entries/private")
async def delete_private(event_id: uuid.UUID, entries: EntryServiceDep) -> PrivateDeletedOut:
    """Delete the list's private columns now, before the retention period ends. Owner only; 409
    if they're already deleted or there's no list. IDs and the public record stay."""
    return PrivateDeletedOut(entries=await entries.delete_private(event_id))
