"""Every API response that doesn't say how to cache it says ``no-store``: Cloudflare caches
``.csv`` by extension, whatever the cookie, so an export without it could be served to anyone."""

import pytest
from fakes import SignIn
from fastapi.testclient import TestClient

pytestmark = pytest.mark.db


def test_responses_without_their_own_cache_control_are_no_store(
    sign_in: SignIn, client: TestClient
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    imported = ada.post(
        f"/events/{event_id}/entries/import",
        files={"file": ("list.csv", b"name\nAda\nGrace\n")},
        data={"label_column": "name"},
    )
    assert imported.status_code == 200, imported.text

    export = ada.get(f"/events/{event_id}/entries/export.csv")
    assert export.status_code == 200
    assert export.headers["cache-control"] == "no-store"
    details = ada.get(f"/events/{event_id}")
    assert details.status_code == 200
    assert details.headers["cache-control"] == "no-store"

    public = client.get(f"/public/events/{event_id}")  # a route that sets its own keeps it
    assert public.status_code == 200
    assert public.headers["cache-control"] == "public, max-age=60"
