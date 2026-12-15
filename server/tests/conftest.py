"""Server test fixtures. Tests marked ``db`` need Postgres at GLASSBOWL_TEST_DATABASE_URL.

``just db-up`` starts one (with a ``glassbowl_test`` database); without the variable those tests
are skipped, unless GLASSBOWL_REQUIRE_DB is set, as in CI, where a skip is a failure.
"""

import asyncio
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fakes import FakeClock, Outbox, SignIn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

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


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    assert TEST_DATABASE_URL
    config = Config(SERVER_DIR / "alembic.ini")
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")
    return TEST_DATABASE_URL


async def _truncate(url: str) -> None:
    engine = create_engine(url)
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    await engine.dispose()


@pytest.fixture
def database_url(migrated_database_url: str) -> str:
    """A migrated, empty test database."""
    asyncio.run(_truncate(migrated_database_url))
    return migrated_database_url


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


@pytest.fixture
def make_app(database_url: str, clock: FakeClock, outbox: Outbox) -> Callable[[], FastAPI]:
    def make() -> FastAPI:
        settings = Settings(database_url=database_url, secure_cookies=False)
        return create_app(settings, email_sender=outbox, clock=clock)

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
