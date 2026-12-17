from collections.abc import Iterator

import pytest
from app_settings import local_settings
from fakes import Outbox
from fastapi.testclient import TestClient

from glassbowl_server.app import create_app


@pytest.fixture
def no_database() -> Iterator[TestClient]:
    """An app whose database refuses connections at once."""
    with TestClient(create_app(local_settings(), email_sender=Outbox())) as client:
        yield client


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_health_answers_without_postgres(no_database: TestClient, method: str) -> None:
    """Up while the database is unreachable: it never queries it. The keep-alive pings it every
    10 minutes, and a query would keep Neon awake."""
    response = no_database.request(method, "/health")
    assert response.status_code == 200


def test_health_says_ok_and_is_never_cached(no_database: TestClient) -> None:
    response = no_database.get("/health")
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.db
def test_the_database_check_is_ok_when_postgres_answers(client: TestClient) -> None:
    response = client.get("/health/database")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_the_database_check_is_unavailable_without_postgres(no_database: TestClient) -> None:
    response = no_database.get("/health/database")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable"}
