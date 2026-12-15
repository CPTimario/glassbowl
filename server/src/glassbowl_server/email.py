"""Outgoing email. The provider isn't chosen yet; until then messages go to the log."""

import logging
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    body: str


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class LogEmailSender:
    """Writes each message to the log: enough for local development, never for production."""

    async def send(self, message: EmailMessage) -> None:
        logger.warning("email to %s: %s\n%s", message.to, message.subject, message.body)
