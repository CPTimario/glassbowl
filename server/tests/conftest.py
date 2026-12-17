"""Server test fixtures. Tests marked ``db`` need Postgres at GLASSBOWL_TEST_DATABASE_URL.

``just db-up`` starts one (with a ``glassbowl_test`` database); without the variable those tests
are skipped, unless GLASSBOWL_REQUIRE_DB is set, as in CI, where a skip is a failure.
"""

import asyncio
import os
import re
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fakes import FakeBeacons, FakeClock, FakeGateway, Outbox, SignIn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text
from stripe_events import WEBHOOK_SECRET

from glassbowl_server.app import create_app
from glassbowl_server.config import Settings
from glassbowl_server.csrf import CLIENT_HEADER
from glassbowl_server.db import Base, create_engine

SERVER_DIR = Path(__file__).parents[1]
CLIENT_HEADERS = {CLIENT_HEADER: "tests"}
TEST_DATABASE_URL = os.environ.get("GLASSBOWL_TEST_DATABASE_URL")
REQUIRE_DB = bool(os.environ.get("GLASSBOWL_REQUIRE_DB"))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if TEST_DATABASE_URL:
        return
    if REQUIRE_DB:
        raise pytest.UsageError("GLASSBOWL_REQUIRE_DB is set but GLASSBOWL_TEST_DATABASE_URL isn't")
    skip = pytest.mark.skip(reason="set GLASSBOWL_TEST_DATABASE_URL (see `just db-up`)")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def alembic_config() -> Config:
    return Config(SERVER_DIR / "alembic.ini")


def _app_test_login() -> str:
    """The restricted login the tests connect as, named in GLASSBOWL_TEST_APP_LOGIN."""
    name = os.environ.get("GLASSBOWL_TEST_APP_LOGIN", "")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", name):
        raise pytest.UsageError("set GLASSBOWL_TEST_APP_LOGIN to a lowercase Postgres role name")
    return name


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    """The test database, migrated, as its owner (a superuser in Compose and CI)."""
    assert TEST_DATABASE_URL
    config = Config(SERVER_DIR / "alembic.ini")
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")
    asyncio.run(_ensure_app_login(TEST_DATABASE_URL, _app_test_login()))
    return TEST_DATABASE_URL


async def _ensure_app_login(owner_url: str, login: str) -> None:
    """A login in the ``glassbowl_app`` role, as production's app login is."""
    engine = create_engine(owner_url)
    async with engine.begin() as connection:
        exists = await connection.scalar(
            text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": login}
        )
        if not exists:  # the name was checked against a strict pattern above
            await connection.execute(text(f"CREATE ROLE {login} LOGIN IN ROLE glassbowl_app"))
    await engine.dispose()


async def _truncate(owner_url: str) -> None:
    engine = create_engine(owner_url)
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    async with engine.begin() as connection:
        # Replica mode skips ordinary triggers, including the audit log's guard. Superuser only.
        await connection.execute(text("SET LOCAL session_replication_role = replica"))
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    await engine.dispose()


@pytest.fixture
def owner_database_url(migrated_database_url: str) -> str:
    """A migrated, empty test database, connecting as its owner (privileged)."""
    asyncio.run(_truncate(migrated_database_url))
    return migrated_database_url


@pytest.fixture
def database_url(owner_database_url: str) -> str:
    """The same empty database, connecting as the app does: a member of ``glassbowl_app``."""
    # The test databases trust connections (Compose and CI), so the login has no password.
    url = make_url(owner_database_url).set(username=_app_test_login(), password=None)
    return url.render_as_string(hide_password=False)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


@pytest.fixture
def beacons() -> FakeBeacons:
    return FakeBeacons()


@pytest.fixture
def payment_gateway() -> FakeGateway:
    return FakeGateway()


@pytest.fixture
def make_app(
    database_url: str,
    clock: FakeClock,
    outbox: Outbox,
    beacons: FakeBeacons,
    payment_gateway: FakeGateway,
) -> Callable[[], FastAPI]:
    """Apps for the test database. The resolver doesn't run on its own: tests call it."""

    def make() -> FastAPI:
        settings = Settings(
            database_url=database_url,
            secure_cookies=False,
            resolver_enabled=False,
            version_cache_ttl=timedelta(0),  # tests see every change at once
            stripe_webhook_secret=WEBHOOK_SECRET,
        )
        return create_app(
            settings,
            email_sender=outbox,
            clock=clock,
            beacon_source=beacons,
            payment_gateway=payment_gateway,
        )

    return make


@pytest.fixture
def client(make_app: Callable[[], FastAPI]) -> Iterator[TestClient]:
    with TestClient(make_app(), headers=CLIENT_HEADERS) as client:
        yield client


@pytest.fixture
def sign_in(make_app: Callable[[], FastAPI], outbox: Outbox) -> Iterator[SignIn]:
    """``sign_in(email)``: a client of its own (its own cookie jar), signed in as ``email``."""
    clients: list[TestClient] = []

    def sign_in(email: str) -> TestClient:
        client = TestClient(make_app(), headers=CLIENT_HEADERS).__enter__()
        clients.append(client)
        assert client.post("/auth/sign-in", json={"email": email}).status_code == 202
        token = outbox.sign_in_token(email.strip().lower())
        assert client.post("/auth/sign-in/complete", json={"token": token}).status_code == 200
        return client

    yield sign_in
    for client in clients:
        client.__exit__(None, None, None)
