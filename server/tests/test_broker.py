"""The LISTEN broker with a fake connection, its connect arguments, and single-flight caching."""

import asyncio
import uuid
from collections.abc import Callable
from typing import Any

import pytest

from glassbowl_server.live.broker import CHANNEL, Broker, connect_args
from glassbowl_server.services.live import SingleFlight


class FakeConnection:
    def __init__(self, *, fail_listen: bool = False) -> None:
        self.fail_listen = fail_listen
        self.listener: Callable[..., None] | None = None
        self.on_lost: Callable[[Any], None] | None = None
        self.closed = False

    async def add_listener(self, channel: str, callback: Callable[..., None]) -> None:
        assert channel == CHANNEL
        if self.fail_listen:
            raise OSError("connection reset")
        self.listener = callback

    def add_termination_listener(self, callback: Callable[[Any], None]) -> None:
        self.on_lost = callback

    def is_closed(self) -> bool:
        return self.closed

    async def close(self) -> None:
        self.closed = True

    def notify(self, payload: str) -> None:
        assert self.listener is not None
        self.listener(self, 1, CHANNEL, payload)

    def lose(self) -> None:
        self.closed = True
        assert self.on_lost is not None
        self.on_lost(self)


class FakeConnect:
    def __init__(self, **options: Any) -> None:
        self.options = options
        self.connections: list[FakeConnection] = []
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **args: Any) -> FakeConnection:
        self.calls.append(args)
        connection = FakeConnection(**self.options)
        self.connections.append(connection)
        return connection


def test_the_broker_listens_only_while_someone_is_subscribed() -> None:
    connect = FakeConnect()
    broker = Broker({"host": "db"}, connect=connect)
    event_id, other = uuid.uuid4(), uuid.uuid4()

    async def scenario() -> None:
        assert not broker.listening
        async with broker.subscribe(event_id) as queue:
            assert broker.listening and connect.calls == [{"host": "db"}]
            connection = connect.connections[0]
            connection.notify(f"{other}:3")  # another event's record
            connection.notify("not a notification")
            connection.notify(f"{event_id}:5")
            assert await queue.get() == 5
            assert queue.empty()
        assert not broker.listening and connection.closed

    asyncio.run(scenario())


def test_a_lost_connection_ends_streams_and_the_next_subscriber_reconnects() -> None:
    connect = FakeConnect()
    broker = Broker({}, connect=connect)
    event_id = uuid.uuid4()

    async def scenario() -> None:
        async with broker.subscribe(event_id) as queue:
            connect.connections[0].lose()
            assert await queue.get() is None
            assert not broker.listening
            async with broker.subscribe(event_id) as again:
                assert len(connect.connections) == 2 and broker.listening
                connect.connections[1].notify(f"{event_id}:9")
                assert await again.get() == 9

    asyncio.run(scenario())


def test_a_failed_listen_closes_the_connection() -> None:
    connect = FakeConnect(fail_listen=True)
    broker = Broker({}, connect=connect)

    async def scenario() -> None:
        with pytest.raises(OSError, match="reset"):
            async with broker.subscribe(uuid.uuid4()):
                pass
        assert connect.connections[0].closed and not broker.listening

    asyncio.run(scenario())


def test_shutting_down_ends_open_streams() -> None:
    broker = Broker({}, connect=FakeConnect())

    async def scenario() -> None:
        async with broker.subscribe(uuid.uuid4()) as queue:
            await broker.close()
            assert await queue.get() is None

    asyncio.run(scenario())


def test_connect_args_keep_the_tls_mode_and_drop_what_asyncpg_would_send_to_the_server() -> None:
    neon = "postgresql+asyncpg://app:secret@ep-x.neon.tech/glassbowl?sslmode=require&channel_binding=require"
    assert connect_args(neon) == {
        "host": "ep-x.neon.tech",
        "database": "glassbowl",
        "user": "app",
        "password": "secret",
        "ssl": "require",
    }
    assert connect_args("postgresql+asyncpg://app@localhost:5432/db?ssl=verify-full")["ssl"] == (
        "verify-full"
    )
    assert "ssl" not in connect_args("postgresql+asyncpg://app@localhost/db")
    with pytest.raises(ValueError, match="TLS mode"):
        connect_args("postgresql+asyncpg://app@localhost/db?sslmode=sometimes")


def test_single_flight_shares_one_computation_between_concurrent_callers() -> None:
    flights: SingleFlight[int] = SingleFlight()
    computed = 0

    async def compute() -> int:
        nonlocal computed
        computed += 1
        await asyncio.sleep(0.01)
        return 42

    async def scenario() -> list[int]:
        return list(await asyncio.gather(*(flights.run("key", compute) for _ in range(20))))

    assert asyncio.run(scenario()) == [42] * 20
    assert computed == 1


def test_single_flight_passes_failures_to_every_waiter_and_then_retries() -> None:
    flights: SingleFlight[int] = SingleFlight()
    attempts = 0

    async def compute() -> int:
        nonlocal attempts
        attempts += 1
        await asyncio.sleep(0.01)
        if attempts == 1:
            raise LookupError("not yet")
        return 7

    async def scenario() -> list[object]:
        return list(
            await asyncio.gather(
                flights.run("k", compute), flights.run("k", compute), return_exceptions=True
            )
        )

    results = asyncio.run(scenario())
    assert all(isinstance(r, LookupError) for r in results)
    assert asyncio.run(flights.run("k", compute)) == 7
