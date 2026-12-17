"""Test doubles shared by the server tests."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from glassbowl_draw.drand import Beacon, BeaconSignatureInvalidError, BeaconUnavailableError
from glassbowl_server.errors import EmailUnavailableError
from glassbowl_server.integrations.email import EmailMessage
from glassbowl_server.integrations.payments import Checkout, CheckoutRequest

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
    down: bool = False  # True: sending fails the way Resend being unreachable does

    async def send(self, message: EmailMessage) -> None:
        if self.down:
            raise EmailUnavailableError("the email couldn't be sent; try again in a moment")
        self.messages.append(message)

    def last_to(self, email: str) -> EmailMessage:
        return next(m for m in reversed(self.messages) if m.to == email)

    def sign_in_token(self, email: str) -> str:
        link = next(word for word in self.last_to(email).body.split() if "/sign-in?" in word)
        return parse_qs(urlparse(link).query)["token"][0]


@dataclass
class FakeBeacons:
    """Beacons by round: ``publish`` makes one available; others raise ``BeaconUnavailableError``,
    and rounds in ``forged`` raise ``BeaconSignatureInvalidError``. Signatures aren't checked
    here; the real source verifies them before returning. ``latest`` is drand's newest round as
    the server sees it (``None``: drand unreachable)."""

    published: dict[int, bytes] = field(default_factory=dict)
    fetches: list[int] = field(default_factory=list)
    forged: set[int] = field(default_factory=set)
    latest: int | None = 0

    def publish(self, round_: int, randomness: bytes) -> None:
        self.published[round_] = randomness

    async def fetch(self, round_: int) -> Beacon:
        self.fetches.append(round_)
        if round_ in self.forged:
            raise BeaconSignatureInvalidError(f"round {round_} forged")
        if round_ not in self.published:
            raise BeaconUnavailableError(f"round {round_} not published")
        return Beacon(round_, self.published[round_], b"\x01" * 48)

    async def latest_round(self) -> int:
        if self.latest is None:
            raise BeaconUnavailableError("drand unreachable")
        return self.latest


@dataclass
class FakeGateway:
    """Stands in for Stripe: records each checkout and returns a made-up session and page.
    ``event_passes`` are the PaymentIntents Stripe would say are ours."""

    requests: list[CheckoutRequest] = field(default_factory=list)
    event_passes: set[str] = field(default_factory=set)

    async def create_checkout(self, request: CheckoutRequest) -> Checkout:
        self.requests.append(request)
        n = len(self.requests)
        return Checkout(f"cs_test_{n}", f"https://checkout.stripe.test/c/pay/cs_test_{n}")

    async def is_event_pass(self, payment_intent: str) -> bool:
        return payment_intent in self.event_passes
