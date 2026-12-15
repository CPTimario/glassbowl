"""Postgres ``LISTEN`` for the operator console's live stream.

Every audit append sends ``NOTIFY glassbowl_audit, '<event id>:<seq>'`` in its own transaction
(``repositories/audit.py``), so a notification arrives only once the record is committed, whichever
process or instance wrote it. The broker holds one ``LISTEN`` connection, and only while at least
one console is subscribed: Neon's free compute sleeps after five minutes without queries, and an
open connection would keep it awake. ``LISTEN`` needs a session-level connection, so in production
this uses Neon's direct endpoint (``GLASSBOWL_LISTEN_DATABASE_URL``), not the transaction pooler.

Notifications carry only the seq; streams read the records themselves, so a lost or coalesced
notification costs nothing but latency. If the connection drops, every subscriber's queue gets
``None``: streams end, and browsers reconnect with ``Last-Event-ID``.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import asyncpg  # type: ignore[import-untyped]  # no type information published
from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

CHANNEL = "glassbowl_audit"

type Connect = Callable[..., Awaitable[Any]]
SSL_MODES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})


def notification(event_id: uuid.UUID, seq: int) -> str:
    return f"{event_id}:{seq}"


def connect_args(sqlalchemy_url: str) -> dict[str, Any]:
    """``asyncpg.connect`` arguments for a SQLAlchemy URL. Passed as a DSN, asyncpg would send
    query parameters it doesn't know (``channel_binding``, SQLAlchemy's ``ssl``) to the server
    as settings, which Postgres refuses: so only the TLS mode is kept, as ``ssl``."""
    url = make_url(sqlalchemy_url)
    args: dict[str, Any] = url.translate_connect_args(username="user")
    query = {k: v if isinstance(v, str) else v[-1] for k, v in url.query.items()}
    mode = query.pop("sslmode", None) or query.pop("ssl", None)
    if mode is not None:
        if mode not in SSL_MODES:
            raise ValueError(f"unknown TLS mode {mode!r} in the LISTEN database URL")
        args["ssl"] = mode
    ignored = sorted(set(query) - {"ssl", "sslmode"})
    if ignored:
        logger.info("LISTEN connection: ignoring URL parameters %s", ignored)
    return args


class Broker:
    def __init__(self, args: dict[str, Any], connect: Connect = asyncpg.connect) -> None:
        self.args = args
        self.connect = connect
        self._connection: Any = None
        self._subscribers: dict[uuid.UUID, set[asyncio.Queue[int | None]]] = {}
        self._lock = asyncio.Lock()

    @property
    def listening(self) -> bool:
        return self._connection is not None

    @contextlib.asynccontextmanager
    async def subscribe(self, event_id: uuid.UUID) -> AsyncIterator[asyncio.Queue[int | None]]:
        """A queue of the event's new audit seqs (``None``: the connection was lost)."""
        queue: asyncio.Queue[int | None] = asyncio.Queue()
        async with self._lock:
            if self._connection is None:
                await self._open()
            self._subscribers.setdefault(event_id, set()).add(queue)
        try:
            yield queue
        finally:
            async with self._lock:
                queues = self._subscribers.get(event_id, set())
                queues.discard(queue)
                if not queues:
                    self._subscribers.pop(event_id, None)
                if not self._subscribers:
                    await self._close()

    async def close(self) -> None:
        """At shutdown: end every open stream, then drop the connection."""
        async with self._lock:
            self._end_streams()
            await self._close()

    async def _open(self) -> None:
        connection = await self.connect(**self.args)
        try:
            await connection.add_listener(CHANNEL, self._on_notification)
            connection.add_termination_listener(self._on_lost)
        except BaseException:
            await connection.close()
            raise
        self._connection = connection

    async def _close(self) -> None:
        connection, self._connection = self._connection, None
        if connection is not None and not connection.is_closed():
            await connection.close()

    def _on_notification(self, _connection: Any, _pid: int, _channel: str, payload: str) -> None:
        event, _, seq = payload.partition(":")
        try:
            event_id, number = uuid.UUID(event), int(seq)
        except ValueError:
            logger.warning("ignoring malformed notification %r", payload)
            return
        for queue in self._subscribers.get(event_id, ()):
            queue.put_nowait(number)

    def _on_lost(self, connection: Any) -> None:
        if connection is not self._connection:
            return  # one this broker closed itself
        logger.warning("the LISTEN connection was lost; live streams will reconnect")
        self._connection = None
        self._end_streams()

    def _end_streams(self) -> None:
        for queues in self._subscribers.values():
            for queue in queues:
                queue.put_nowait(None)
