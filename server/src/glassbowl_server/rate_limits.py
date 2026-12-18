"""Rate limits held in memory, so counting a request never costs a database query.

The API runs as one process on one instance, so one in-memory count per key is the whole truth.
The counts start again when the process restarts (Render's free tier sleeps after 15 minutes
idle), which only ever lets a little more through, never less.
"""

import ipaddress
import math
import re
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Any, NoReturn

from pydantic import BeforeValidator, PlainSerializer

from glassbowl_server.clock import Clock
from glassbowl_server.errors import RateLimitedError

_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}
_RATE = re.compile(r"\s*(\d+)\s*/\s*(\d*)\s*([smhd])\s*")


@dataclass(frozen=True)
class Rate:
    """At most ``count`` times per ``per``."""

    count: int
    per: timedelta

    def __post_init__(self) -> None:
        if self.count < 1 or self.per <= timedelta(0):
            raise ValueError("a rate needs a count of at least 1 and a positive window")

    @classmethod
    def parse(cls, text: str) -> "Rate":
        """``"5/15m"``: 5 per 15 minutes; ``"30/h"``: 30 an hour. Units are s, m, h and d."""
        found = _RATE.fullmatch(text)
        if found is None:
            raise ValueError(f"a rate looks like 5/15m or 30/h, not {text!r}")
        count, amount, unit = found.groups()
        return cls(int(count), timedelta(**{_UNITS[unit]: int(amount or 1)}))

    def __str__(self) -> str:
        return f"{self.count}/{int(self.per.total_seconds())}s"


def _rate(value: Any) -> Any:
    return Rate.parse(value) if isinstance(value, str) else value


RateSetting = Annotated[Rate, BeforeValidator(_rate), PlainSerializer(str)]
"""A ``Rate`` in settings, written like ``5/15m`` in the environment."""


def retry_after(seconds: float) -> int:
    """Whole seconds to wait, at least one."""
    return max(1, math.ceil(seconds))


class RateLimiter:
    """A sliding window per key: a key may act ``rate.count`` times in any ``rate.per``.

    It holds at most ``max_keys`` keys. Quiet keys are forgotten as it goes; if it's still full
    of keys active within the window (someone cycling through addresses), new keys are refused
    until some go quiet, so memory stays bounded however the keys are chosen."""

    _SWEEP_EVERY = 1000
    MAX_KEYS = 50_000

    def __init__(self, name: str, rate: Rate, clock: Clock, max_keys: int = MAX_KEYS) -> None:
        self.name = name
        self.rate = rate
        self.clock = clock
        self.max_keys = max_keys
        self._seen: dict[str, deque[datetime]] = {}
        self._checks = 0

    def hit(self, key: str) -> None:
        """Count one action by ``key``, or raise ``RateLimitedError`` if it's had its share."""
        now = self.clock()
        self._checks += 1
        if self._checks % self._SWEEP_EVERY == 0:
            self._sweep(now)
        times = self._seen.get(key)
        if times is None:
            if len(self._seen) >= self.max_keys:
                self._sweep(now)
            if len(self._seen) >= self.max_keys:
                self._refuse(min(t[-1] for t in self._seen.values()) + self.rate.per - now)
            times = self._seen[key] = deque(maxlen=self.rate.count)
        if len(times) == self.rate.count and times[0] > now - self.rate.per:
            self._refuse(times[0] + self.rate.per - now)
        times.append(now)  # drops the oldest once full

    def _refuse(self, wait: timedelta) -> NoReturn:
        raise RateLimitedError(
            f"too many {self.name}; try again in a little while",
            {"limit": self.name, "retry_after": retry_after(wait.total_seconds())},
        )

    def _sweep(self, now: datetime) -> None:
        # Forget keys that have been quiet for a whole window, so memory follows recent use.
        quiet = [key for key, times in self._seen.items() if times[-1] <= now - self.rate.per]
        for key in quiet:
            del self._seen[key]


@dataclass(frozen=True)
class RateLimits:
    """The API's rate limits, one limiter each (``Settings`` names the rates)."""

    sign_in_per_email: RateLimiter
    sign_in_per_ip: RateLimiter
    sign_in_overall: RateLimiter
    sign_in_codes_per_ip: RateLimiter
    imports_per_account: RateLimiter


def ip_key(address: str) -> str | None:
    """The key an IP address is counted under: an IPv4 address as it is, an IPv6 address by its
    /64 (what one household or server is given), or ``None`` if it isn't an address."""
    try:
        ip = ipaddress.ip_address(address.strip())
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def email_key(email: str) -> str:
    """The key an (already normalised) address is counted under: without a ``+tag``, so one
    inbox can't be flooded under many tagged addresses."""
    local, at, domain = email.partition("@")
    return f"{local.partition('+')[0]}{at}{domain}"
