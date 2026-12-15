"""Server test fixtures. Tests marked ``db`` need Postgres at GLASSBOWL_TEST_DATABASE_URL.

``just db-up`` starts one (with a ``glassbowl_test`` database); without the variable those tests
are skipped, unless GLASSBOWL_REQUIRE_DB is set, as in CI, where a skip is a failure.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient

from glassbowl_server.app import create_app
from glassbowl_server.config import Settings

SERVER_DIR = Path(__file__).parents[1]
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
def database_url() -> str:
    assert TEST_DATABASE_URL
    return TEST_DATABASE_URL


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(database_url=database_url))) as client:
        yield client


@pytest.fixture
def alembic_config() -> Config:
    return Config(SERVER_DIR / "alembic.ini")
