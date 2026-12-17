"""In-memory caches for public views: each computed once per key, however many ask at once.

Public views are polled by every projector and phone at an event, so these keep that to one
database read per event and moment, and none at all once clients stop asking.
"""

import asyncio
import time
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Hashable


class SingleFlight[T]:
    """At most one computation per key at a time: callers that arrive while one runs share its
    result. When the version moves, every phone asks for the same new result at once."""

    def __init__(self) -> None:
        self._running: dict[Hashable, asyncio.Future[T]] = {}

    async def run(self, key: Hashable, compute: Callable[[], Awaitable[T]]) -> T:
        running = self._running.get(key)
        if running is not None:
            try:
                return await asyncio.shield(running)
            except asyncio.CancelledError:
                if running.cancelled():  # its caller went away, not ours: compute it ourselves
                    return await self.run(key, compute)
                raise
        future: asyncio.Future[T] = asyncio.get_running_loop().create_future()
        future.add_done_callback(lambda f: f.cancelled() or f.exception())  # no "never retrieved"
        self._running[key] = future
        try:
            value = await compute()
        except asyncio.CancelledError:
            future.cancel()
            raise
        except Exception as error:
            future.set_exception(error)
            raise
        else:
            future.set_result(value)
            return value
        finally:
            del self._running[key]


class VersionCache:
    """Each event's public version, held for ``ttl`` seconds: polling clients cost at most one
    query per event per ``ttl``, and none at all once they stop."""

    def __init__(self, ttl: float) -> None:
        self.ttl = ttl
        self._versions: dict[uuid.UUID, tuple[float, int]] = {}
        self.flights: SingleFlight[int] = SingleFlight()

    def get(self, event_id: uuid.UUID) -> int | None:
        held = self._versions.get(event_id)
        if held is None or held[0] <= time.monotonic():
            return None
        return held[1]

    def put(self, event_id: uuid.UUID, version: int) -> None:
        if self.ttl > 0:
            self._versions[event_id] = (time.monotonic() + self.ttl, version)


class ResultCache[V]:
    """Rendered public views, least recently used first out. They never change, so the only
    limit is memory."""

    def __init__(self, size: int = 256) -> None:
        self.size = size
        self._results: OrderedDict[tuple[uuid.UUID, int], V] = OrderedDict()
        self.flights: SingleFlight[V] = SingleFlight()

    def get(self, key: tuple[uuid.UUID, int]) -> V | None:
        if key in self._results:
            self._results.move_to_end(key)
        return self._results.get(key)

    def put(self, key: tuple[uuid.UUID, int], value: V) -> None:
        self._results[key] = value
        if len(self._results) > self.size:
            self._results.popitem(last=False)

    def clear(self) -> None:
        self._results.clear()
