"""Test doubles shared by the server tests."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from glassbowl_server.email import EmailMessage

SignIn = Callable[[str], TestClient]


@dataclass
class FakeClock:
    now: datetime = field(default_factory=lambda: datetime(2027, 4, 1, 9, 0, tzinfo=UTC))

    def __call__(self) -> datetime:
        return self.now

    def advance(self, by: timedelta) -> None:
        self.now += by


@dataclass
class Outbox:
    messages: list[EmailMessage] = field(default_factory=list)

    async def send(self, message: EmailMessage) -> None:
        self.messages.append(message)

    def last_to(self, email: str) -> EmailMessage:
        return next(m for m in reversed(self.messages) if m.to == email)

    def sign_in_token(self, email: str) -> str:
        link = next(word for word in self.last_to(email).body.split() if "/sign-in?" in word)
        return parse_qs(urlparse(link).query)["token"][0]
