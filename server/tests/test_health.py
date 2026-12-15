import pytest
from fakes import Outbox
from fastapi.testclient import TestClient

from glassbowl_server.app import create_app
from glassbowl_server.config import Settings


@pytest.mark.db
def test_health_is_ok_when_postgres_answers(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_is_unavailable_without_postgres() -> None:
    # Port 1 on localhost refuses connections at once.
    settings = Settings(database_url="postgresql+asyncpg://nobody:x@127.0.0.1:1/none")
    with TestClient(create_app(settings, email_sender=Outbox())) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable"}
