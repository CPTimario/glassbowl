"""Outgoing email: through Resend's HTTPS API in production (Render's free plan blocks SMTP),
or to the log for local development."""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

import httpx2

from glassbowl_server.errors import EmailUnavailableError

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_SENDER = "Glassbowl <noreply@mail.glassbowl.app>"


@dataclass(frozen=True)
class EmailMessage:
    """``body`` is the plain text, always sent; ``html``, when given, goes with it."""

    to: str
    subject: str
    body: str
    html: str | None = None


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class LogEmailSender:
    """Writes each message's plain text to the log: enough for local development, never for
    production (``Settings`` refuses it wherever the app looks deployed)."""

    async def send(self, message: EmailMessage) -> None:
        logger.warning("email to %s: %s\n%s", message.to, message.subject, message.body)


class ResendEmailSender:
    """Sends email through Resend (``POST /emails``): the plain text, and the HTML when there is
    one.

    A failed send raises ``EmailUnavailableError`` (503), so the caller can ask again: a sign-in
    link is worth nothing if it never arrives. One retry, with the same idempotency key so
    Resend never sends a message twice, covers a dropped connection, a timeout, a brief outage
    or a moment over the rate limit; a refused request or a used-up quota isn't retried. The
    whole send takes at most ``_TOTAL_SECONDS``.

    The HTTP client opens on the first send and ``close`` ends it, so the app can open and close
    it with each run (and each event loop) of its lifespan."""

    _ATTEMPTS = 2
    _TOTAL_SECONDS = 12.0
    _TIMEOUT = httpx2.Timeout(5.0, connect=3.0)
    _PAUSE = 0.5
    """Before retrying after a server error or a timeout."""
    _MAX_RATE_WAIT = 2.0

    def __init__(
        self,
        api_key: str,
        sender: str = DEFAULT_SENDER,
        transport: httpx2.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.sender = sender
        self._api_key = api_key
        self._transport = transport
        self._sleep = sleep
        self._client: httpx2.AsyncClient | None = None

    def _http(self) -> httpx2.AsyncClient:
        if self._client is None:
            self._client = httpx2.AsyncClient(
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "User-Agent": "glassbowl-server",
                },
                timeout=self._TIMEOUT,
                transport=self._transport,
            )
        return self._client

    async def send(self, message: EmailMessage) -> None:
        try:
            async with asyncio.timeout(self._TOTAL_SECONDS):
                await self._send(message)
        except TimeoutError:
            logger.warning("Resend didn't answer within %.0f s", self._TOTAL_SECONDS)
            raise EmailUnavailableError(
                "the email couldn't be sent; try again in a moment"
            ) from None

    async def _send(self, message: EmailMessage) -> None:
        body = {
            "from": self.sender,
            "to": [message.to],
            "subject": message.subject,
            "text": message.body,
        }
        if message.html is not None:
            body["html"] = message.html
        headers = {"Idempotency-Key": str(uuid.uuid4())}
        for attempt in range(1, self._ATTEMPTS + 1):
            last = attempt == self._ATTEMPTS
            try:
                response = await self._http().post(RESEND_URL, json=body, headers=headers)
            except httpx2.HTTPError as error:
                logger.warning("Resend unreachable (attempt %d): %s", attempt, type(error).__name__)
                if not last:
                    await self._sleep(self._PAUSE)
                continue
            if response.is_success:
                return
            wait = self._retry_wait(response, attempt)
            if wait is None:
                break
            if not last:
                await self._sleep(wait)
        raise EmailUnavailableError("the email couldn't be sent; try again in a moment")

    def _retry_wait(self, response: httpx2.Response, attempt: int) -> float | None:
        """How long to wait before retrying ``response``, or ``None`` if retrying can't help.
        Logs the status and Resend's error name only, never the message or the reply's text."""
        name = _error_name(response)
        status = response.status_code
        if name in {"daily_quota_exceeded", "monthly_quota_exceeded"}:
            logger.error("Resend's sending quota is used up (%s): no email until it resets", name)
            return None
        logger.error("Resend refused an email (attempt %d): %d %s", attempt, status, name)
        if status == 429:  # noqa: PLR2004 - over the rate limit: wait as Resend asks
            return min(_seconds(response.headers.get("retry-after")), self._MAX_RATE_WAIT)
        if status == 409 and name == "concurrent_idempotent_requests":  # noqa: PLR2004
            return self._PAUSE  # the first attempt is still being handled
        if status >= 500:  # noqa: PLR2004
            return self._PAUSE
        return None  # our request is wrong (key, sender, address): retrying won't help

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def _error_name(response: httpx2.Response) -> str:
    try:
        name = response.json().get("name")
    except (ValueError, AttributeError):
        return "unknown"
    return name if isinstance(name, str) else "unknown"


def _seconds(value: str | None) -> float:
    try:
        return max(0.0, float(value)) if value else 1.0
    except ValueError:
        return 1.0
