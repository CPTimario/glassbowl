"""Free-tier abuse limits (#37): a cap on free events, rate limits on sign-in and uploads, and a
verified email before a list goes live. All of them are settings, read from the environment."""

import asyncio
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from app_settings import local_settings
from fakes import FakeClock, Outbox
from fastapi import FastAPI
from fastapi.testclient import TestClient
from paid import event_with, set_plan
from sqlalchemy import text

from glassbowl_server.api.csrf import CLIENT_HEADER
from glassbowl_server.app import create_app
from glassbowl_server.config import LimitSettings, ProxySettings, RetentionSettings, Settings
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.errors import FreeEventCapError, RateLimitedError
from glassbowl_server.rate_limits import Rate, RateLimiter, email_key, ip_key
from glassbowl_server.repositories.accounts import AccountRepository
from glassbowl_server.rules import plans
from glassbowl_server.services.events import EventService

CLIENT_HEADERS = {CLIENT_HEADER: "tests"}
HOUR = timedelta(hours=1)
MONTH = timedelta(days=30)

# The rules, without a database.


@pytest.mark.parametrize(
    ("text_", "rate"),
    [
        ("5/15m", Rate(5, timedelta(minutes=15))),
        ("30/h", Rate(30, HOUR)),
        (" 10 / 30d ", Rate(10, MONTH)),
        ("1/90s", Rate(1, timedelta(seconds=90))),
    ],
)
def test_rates_are_written_as_a_count_per_window(text_: str, rate: Rate) -> None:
    assert Rate.parse(text_) == rate


@pytest.mark.parametrize("text_", ["5", "5/15", "five/h", "0/h", "5/0m", "5/15w", "-1/h"])
def test_anything_else_is_not_a_rate(text_: str) -> None:
    with pytest.raises(ValueError, match="rate"):
        Rate.parse(text_)


def test_every_limit_is_set_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "GB_DATABASE_URL": "postgresql+asyncpg://app@localhost/glassbowl",
        "GB_LIMITS_FREE_EVENTS_PER_MONTH": "3/30d",
        "GB_LIMITS_SIGN_IN_PER_EMAIL": "2/10m",
        "GB_LIMITS_SIGN_IN_PER_IP": "50/h",
        "GB_LIMITS_IMPORTS_PER_ACCOUNT": "20/h",
        "GB_LIMITS_SIGN_IN_OVERALL": "500/h",
        "GB_PROXY_CLIENT_IP_HEADER": "CF-Connecting-IP",
        "GB_PROXY_EDGE_SECRET": "s3cret",
        "GB_PROXY_TRUST_FORWARDED_FOR": "true",
    }.items():
        monkeypatch.setenv(name, value)
    settings = Settings(_env_file=None)
    assert settings.limits == LimitSettings(
        free_events_per_month=Rate(3, MONTH),
        sign_in_per_email=Rate(2, timedelta(minutes=10)),
        sign_in_per_ip=Rate(50, HOUR),
        imports_per_account=Rate(20, HOUR),
        sign_in_overall=Rate(500, HOUR),
    )
    assert settings.proxy.client_ip_header == "CF-Connecting-IP"
    assert settings.proxy.edge_secret is not None
    assert settings.proxy.edge_secret.get_secret_value() == "s3cret"
    assert settings.proxy.trust_forwarded_for


def test_a_key_acts_its_share_in_any_window_then_waits_for_the_oldest() -> None:
    clock = FakeClock()
    limiter = RateLimiter("uploads", Rate(2, HOUR), clock)
    limiter.hit("ada")
    clock.advance(timedelta(minutes=20))
    limiter.hit("ada")
    limiter.hit("ben")  # each key has its own count
    with pytest.raises(RateLimitedError) as refused:
        limiter.hit("ada")
    assert refused.value.details == {"limit": "uploads", "retry_after": 40 * 60}

    clock.advance(timedelta(minutes=40))  # the first has left the window
    limiter.hit("ada")
    with pytest.raises(RateLimitedError):
        limiter.hit("ada")  # the second is still in it


def test_quiet_keys_are_forgotten() -> None:
    clock = FakeClock()
    limiter = RateLimiter("sign-in links", Rate(1, HOUR), clock)
    for n in range(RateLimiter._SWEEP_EVERY - 1):
        limiter.hit(f"user{n}@example.com")
    clock.advance(HOUR)
    limiter.hit("late@example.com")  # the sweep runs on this one
    assert list(limiter._seen) == ["late@example.com"]


def test_a_full_limiter_refuses_new_keys_until_some_go_quiet() -> None:
    clock = FakeClock()
    limiter = RateLimiter("sign-in requests", Rate(5, HOUR), clock, max_keys=3)
    for ip in ("203.0.113.1", "203.0.113.2", "203.0.113.3"):
        limiter.hit(ip)
        clock.advance(timedelta(minutes=10))
    with pytest.raises(RateLimitedError) as refused:
        limiter.hit("203.0.113.4")
    assert refused.value.details == {"limit": "sign-in requests", "retry_after": 30 * 60}
    limiter.hit("203.0.113.1")  # keys it holds still count as before
    clock.advance(timedelta(minutes=40))  # .2 (last seen at minute 10) is quiet at minute 70
    limiter.hit("203.0.113.4")
    assert len(limiter._seen) == 3


@pytest.mark.parametrize(
    ("address", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        (" 203.0.113.7 ", "203.0.113.7"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:ffff:ffff:ffff:ffff", "2001:db8:1:2::/64"),  # the same household
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("", None),
        ("testclient", None),
        ("203.0.113.7, 198.51.100.1", None),
        ("x" * 5000, None),
    ],
)
def test_addresses_are_counted_by_household(address: str, key: str | None) -> None:
    assert ip_key(address) == key


def test_tagged_addresses_count_as_their_inbox() -> None:
    assert email_key("ada+raffle@example.com") == "ada@example.com"
    assert email_key("ada@example.com") == "ada@example.com"


def test_the_free_event_cap_counts_the_window_and_says_when_one_frees_up() -> None:
    now = datetime(2027, 4, 1, tzinfo=UTC)
    cap = Rate(2, MONTH)
    long_ago = now - MONTH - timedelta(seconds=1)
    plans.check_free_event_cap([long_ago, now - timedelta(days=10)], now, cap)  # one counts
    with pytest.raises(FreeEventCapError) as refused:
        plans.check_free_event_cap([now - timedelta(days=10), now - timedelta(days=1)], now, cap)
    assert refused.value.details == {
        "limit": "free_events_per_month",
        "cap": 2,
        "retry_after": int(timedelta(days=20).total_seconds()),
    }
    assert "2 free events in the last 30 days" in refused.value.message
    with pytest.raises(FreeEventCapError, match="in the last 12 hours"):
        plans.check_free_event_cap([now], now, Rate(1, timedelta(hours=12)))
    with pytest.raises(FreeEventCapError, match="in the last 1 day,"):
        plans.check_free_event_cap([now], now, Rate(1, timedelta(days=1)))


# Through the API.


@pytest.fixture
def make_limited_app(database_url: str, clock: FakeClock, outbox: Outbox) -> Callable[..., FastAPI]:
    """Apps like the shared fixture's, with tight limits a test can set."""

    def make(limits: LimitSettings | None = None, proxy: ProxySettings | None = None) -> FastAPI:
        settings = local_settings(
            database_url,
            retention=RetentionSettings(enabled=False),
            limits=limits or LimitSettings(),
            proxy=proxy or ProxySettings(),
        )
        return create_app(settings, email_sender=outbox, clock=clock)

    return make


@pytest.fixture
def open_client() -> Iterator[Callable[[FastAPI], TestClient]]:
    clients: list[TestClient] = []

    def open_(app: FastAPI) -> TestClient:
        client = TestClient(app, headers=CLIENT_HEADERS).__enter__()
        clients.append(client)
        return client

    yield open_
    for client in clients:
        client.__exit__(None, None, None)


def _signed_in(client: TestClient, outbox: Outbox, email: str) -> TestClient:
    assert client.post("/auth/sign-in", json={"email": email}).status_code == 202
    token = outbox.sign_in_token(email)
    assert client.post("/auth/sign-in/complete", json={"token": token}).status_code == 200
    return client


@pytest.mark.db
def test_sign_in_links_are_limited_per_inbox_per_ip_and_overall(
    make_limited_app: Callable[..., FastAPI],
    open_client: Callable[[FastAPI], TestClient],
    outbox: Outbox,
    clock: FakeClock,
) -> None:
    app = make_limited_app(
        LimitSettings(
            sign_in_per_email=Rate(2, timedelta(minutes=15)),
            sign_in_per_ip=Rate(5, HOUR),
            sign_in_overall=Rate(4, HOUR),
        )
    )
    client = open_client(app)

    def ask(email: str) -> int:
        return client.post("/auth/sign-in", json={"email": email}).status_code

    # An inbox gets its share; more asks get the same answer, but nothing more is sent.
    assert [ask("ada@example.com"), ask(" ADA+x@example.com "), ask("ada@example.com")] == [202] * 3
    assert len(outbox.messages) == 2

    assert ask("ben@example.com") == 202
    assert ask("cy@example.com") == 202  # the fourth link sent: everyone's share for the hour
    refused = client.post("/auth/sign-in", json={"email": "dee@example.com"})  # the IP's sixth
    assert refused.status_code == 429
    assert refused.json()["error"]["details"]["limit"] == "sign-in requests"
    assert refused.headers["retry-after"] == "3600"
    assert refused.headers["cache-control"] == "no-store"
    assert len(outbox.messages) == 4

    clock.advance(HOUR)
    assert ask("dee@example.com") == 202
    assert len(outbox.messages) == 5


@pytest.mark.db
def test_the_overall_limit_protects_the_email_quota(
    make_limited_app: Callable[..., FastAPI],
    open_client: Callable[[FastAPI], TestClient],
    outbox: Outbox,
) -> None:
    app = make_limited_app(
        LimitSettings(sign_in_overall=Rate(2, HOUR)), ProxySettings(trust_forwarded_for=True)
    )
    client = open_client(app)
    for n in (1, 2, 3):
        response = client.post(
            "/auth/sign-in",
            json={"email": f"user{n}@example.com"},
            headers={"X-Forwarded-For": f"203.0.113.{n}"},  # three different visitors
        )
        assert response.status_code == (202 if n < 3 else 429)
    assert response.json()["error"]["details"]["limit"] == "sign-in links"
    assert len(outbox.messages) == 2


@pytest.mark.db
@pytest.mark.parametrize(
    ("proxy", "headers", "counted_as"),
    [
        ({}, {"CF-Connecting-IP": "203.0.113.1", "X-Forwarded-For": "203.0.113.2"}, "peer"),
        ({"trust_forwarded_for": True}, {"X-Forwarded-For": "6.6.6.6, 203.0.113.2"}, "203.0.113.2"),
        (
            {"trust_forwarded_for": True},
            {"X-Forwarded-For": "2001:db8:1:2::9"},
            "2001:db8:1:2::/64",
        ),
        ({"trust_forwarded_for": True}, {"X-Forwarded-For": "not an address"}, "peer"),
        (
            {"client_ip_header": "CF-Connecting-IP", "edge_secret": "s3cret"},
            {"CF-Connecting-IP": "203.0.113.1", "X-Glassbowl-Edge": "s3cret"},
            "203.0.113.1",
        ),
        (  # without the secret, anyone could pick their own address with the header
            {"client_ip_header": "CF-Connecting-IP", "edge_secret": "s3cret"},
            {"CF-Connecting-IP": "203.0.113.1", "X-Glassbowl-Edge": "guess"},
            "peer",
        ),
        (
            {
                "client_ip_header": "CF-Connecting-IP",
                "edge_secret": "s3cret",
                "trust_forwarded_for": True,
            },
            {"CF-Connecting-IP": "203.0.113.1", "X-Forwarded-For": "203.0.113.2"},
            "203.0.113.2",
        ),
        (  # no secret configured: the header is never trusted
            {"client_ip_header": "CF-Connecting-IP"},
            {"CF-Connecting-IP": "203.0.113.1", "X-Glassbowl-Edge": ""},
            "peer",
        ),
    ],
)
def test_the_client_address_comes_from_the_most_trusted_source(
    make_limited_app: Callable[..., FastAPI],
    proxy: dict[str, object],
    headers: dict[str, str],
    counted_as: str,
) -> None:
    app = make_limited_app(proxy=ProxySettings.model_validate(proxy))
    with TestClient(app, headers=CLIENT_HEADERS) as client:
        assert client.post("/auth/sign-in", json={"email": "ada@example.com"}, headers=headers)
        seen = app.state.rate_limits.sign_in_per_ip._seen
    # The test client's own address is "testclient", which isn't an address: "unknown".
    assert list(seen) == ["unknown" if counted_as == "peer" else counted_as]


@pytest.mark.db
def test_uploads_are_rate_limited_per_account(
    make_limited_app: Callable[..., FastAPI],
    open_client: Callable[[FastAPI], TestClient],
    outbox: Outbox,
) -> None:
    app = make_limited_app(LimitSettings(imports_per_account=Rate(3, HOUR)))
    ada = _signed_in(open_client(app), outbox, "ada@example.com")
    event_id = event_with(ada, 3)  # one upload
    paste = {"text": "Ada\nBen"}
    upload = {"file": ("list.csv", b"name\nAda\n")}
    assert ada.post(f"/events/{event_id}/entries/paste", json=paste).status_code == 200
    assert ada.post(f"/events/{event_id}/entries/inspect", files=upload).status_code == 200
    for refused in (
        ada.post(f"/events/{event_id}/entries/paste", json=paste),
        ada.post(f"/events/{event_id}/entries/inspect", files=upload),
        ada.post(f"/events/{event_id}/entries/import", files=upload, data={"label_column": "name"}),
    ):
        assert refused.status_code == 429
        assert refused.json()["error"]["details"]["limit"] == "uploads"

    # The same app (and limiter), another account: its own count.
    assert event_with(_signed_in(ada, outbox, "ben@example.com"), 3)


@pytest.mark.db
def test_an_account_starts_a_capped_number_of_free_events_a_month(
    make_limited_app: Callable[..., FastAPI],
    open_client: Callable[[FastAPI], TestClient],
    outbox: Outbox,
    clock: FakeClock,
    database_url: str,
) -> None:
    app = make_limited_app(LimitSettings(free_events_per_month=Rate(2, MONTH)))
    ada = _signed_in(open_client(app), outbox, "ada@example.com")

    def create(name: str) -> tuple[int, Any]:
        response = ada.post("/events", json={"name": name})
        return response.status_code, response.json()

    first = create("Spring fair")[1]["id"]
    clock.advance(timedelta(days=10))
    assert create("Summer fair")[0] == 201
    status, body = create("Autumn fair")
    assert status == 429
    assert body["error"]["code"] == "free_event_cap"
    assert body["error"]["details"] == {
        "limit": "free_events_per_month",
        "cap": 2,
        "retry_after": int(timedelta(days=20).total_seconds()),
    }
    ben = _signed_in(ada, outbox, "ben@example.com")  # the same client, now as Ben
    assert ben.post("/events", json={"name": "Ben's fair"}).status_code == 201  # per account
    _signed_in(ada, outbox, "ada@example.com")

    set_plan(database_url, str(first))  # a bought event no longer counts
    assert create("Autumn fair")[0] == 201
    status, body = create("Winter fair")  # Summer and Autumn fair, both on day 10, count
    assert (status, body["error"]["details"]["retry_after"]) == (429, MONTH.total_seconds())
    clock.advance(MONTH - timedelta(seconds=1))
    assert create("Winter fair")[0] == 429
    clock.advance(timedelta(seconds=1))  # they leave the window together
    _signed_in(ada, outbox, "ada@example.com")  # the 30-day session has run out meanwhile
    assert create("Winter fair")[0] == 201


async def _unverify(url: str, email: str) -> None:
    engine = create_engine(url)
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE accounts SET verified_at = NULL WHERE email = :email"), {"email": email}
        )
    await engine.dispose()


@pytest.mark.db
def test_a_list_goes_live_only_for_an_account_that_has_confirmed_its_email(
    make_limited_app: Callable[..., FastAPI],
    open_client: Callable[[FastAPI], TestClient],
    outbox: Outbox,
    database_url: str,
) -> None:
    app = make_limited_app()
    ada = _signed_in(open_client(app), outbox, "ada@example.com")
    event_id = event_with(ada, 3)
    asyncio.run(_unverify(database_url, "ada@example.com"))

    refused = ada.post(f"/events/{event_id}/entries/freeze")
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "email_unverified"

    _signed_in(ada, outbox, "ada@example.com")  # using a link confirms it
    assert ada.post(f"/events/{event_id}/entries/freeze").status_code == 200


@pytest.mark.db
def test_an_invited_account_is_unverified_until_it_signs_in(
    make_limited_app: Callable[..., FastAPI],
    open_client: Callable[[FastAPI], TestClient],
    outbox: Outbox,
    database_url: str,
) -> None:
    app = make_limited_app()
    ada = _signed_in(open_client(app), outbox, "ada@example.com")
    event_id = event_with(ada, 3)
    set_plan(database_url, event_id)  # operators need a paid plan
    invited = ada.post(f"/events/{event_id}/operators", json={"email": "ben@example.com"})
    assert invited.status_code == 201, invited.text

    async def verified() -> dict[str, bool]:
        engine = create_engine(database_url)
        async with engine.connect() as connection:
            rows = await connection.execute(text("SELECT email, verified_at FROM accounts"))
            found = {email: at is not None for email, at in rows}
        await engine.dispose()
        return found

    assert asyncio.run(verified()) == {"ada@example.com": True, "ben@example.com": False}
    _signed_in(ada, outbox, "ben@example.com")
    assert asyncio.run(verified()) == {"ada@example.com": True, "ben@example.com": True}


@pytest.mark.db
def test_the_migration_verifies_accounts_that_have_signed_in_or_own_an_event(
    alembic_config: Config, owner_database_url: str
) -> None:
    config = alembic_config
    config.set_main_option("sqlalchemy.url", owner_database_url)
    command.downgrade(config, "0010")
    ids = {name: uuid.uuid4() for name in ("session", "owner", "invited")}

    async def seed() -> None:
        engine = create_engine(owner_database_url)
        async with engine.begin() as connection:
            for name, account_id in ids.items():
                await connection.execute(
                    text("INSERT INTO accounts (id, email) VALUES (:id, :email)"),
                    {"id": account_id, "email": f"{name}@example.com"},
                )
            await connection.execute(
                text(
                    "INSERT INTO sessions (token_hash, account_id, expires_at)"
                    " VALUES (:hash, :id, now() + interval '1 day')"
                ),
                {"hash": b"\x01" * 32, "id": ids["session"]},
            )
            event_id = uuid.uuid4()
            await connection.execute(
                text("INSERT INTO events (id, name) VALUES (:id, 'Fair')"), {"id": event_id}
            )
            await connection.execute(
                text(
                    "INSERT INTO event_members (event_id, account_id, role)"
                    " VALUES (:event, :id, 'owner')"
                ),
                {"event": event_id, "id": ids["owner"]},
            )
        await engine.dispose()

    async def verified() -> dict[str, bool]:
        engine = create_engine(owner_database_url)
        async with engine.connect() as connection:
            rows = await connection.execute(text("SELECT email, verified_at FROM accounts"))
            found = {email.split("@")[0]: at is not None for email, at in rows}
        await engine.dispose()
        return found

    try:
        asyncio.run(seed())
    finally:
        command.upgrade(config, "head")
    assert asyncio.run(verified()) == {"session": True, "owner": True, "invited": False}


@pytest.mark.db
def test_two_events_started_at_once_at_the_cap_take_turns(database_url: str) -> None:
    async def create_both() -> list[str]:
        engine = create_engine(database_url)
        make_session = create_sessionmaker(engine)
        async with make_session() as session:
            owner = await AccountRepository(session).get_or_create("ada@example.com")
            await session.commit()

        async def create(name: str) -> str:
            async with make_session() as session:
                events = EventService(session, owner, Outbox(), "http://app", FakeClock())
                try:
                    await events.create(name, free_events=Rate(1, MONTH))
                except FreeEventCapError:
                    return "refused"
                return "created"

        outcomes = await asyncio.gather(create("Spring fair"), create("Autumn fair"))
        await engine.dispose()
        return sorted(outcomes)

    assert asyncio.run(create_both()) == ["created", "refused"]


@pytest.mark.db
def test_code_attempts_are_limited_per_ip(
    make_limited_app: Callable[..., FastAPI],
    open_client: Callable[[FastAPI], TestClient],
    outbox: Outbox,
    clock: FakeClock,
) -> None:
    app = make_limited_app(LimitSettings(sign_in_codes_per_ip=Rate(3, HOUR)))
    client = open_client(app)

    def try_code(email: str) -> int:
        body = {"email": email, "code": "000000"}
        return client.post("/auth/sign-in/code", json=body).status_code

    # Across addresses, so each code's own 5 tries never come into it.
    assert [try_code(f"user{n}@example.com") for n in (1, 2, 3)] == [401] * 3
    refused = client.post("/auth/sign-in/code", json={"email": "ada@example.com", "code": "1"})
    assert refused.status_code == 422  # malformed: refused before it counts
    refused = client.post("/auth/sign-in/code", json={"email": "ada@example.com", "code": "123456"})
    assert refused.status_code == 429
    assert refused.json()["error"]["details"]["limit"] == "sign-in codes"

    clock.advance(HOUR)
    assert try_code("ada@example.com") == 401
