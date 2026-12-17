import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fakes import FakeClock, Outbox, SignIn
from fastapi.testclient import TestClient

from glassbowl_server.app import create_app
from glassbowl_server.config import Settings
from glassbowl_server.csrf import CLIENT_HEADER
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.repositories.accounts import SignInTokenRepository

pytestmark = pytest.mark.db


def _request_link(client: TestClient, outbox: Outbox, email: str) -> str:
    assert client.post("/auth/sign-in", json={"email": email}).status_code == 202
    return outbox.sign_in_token(email)


def test_sign_in_by_link_opens_a_cookie_session(client: TestClient, outbox: Outbox) -> None:
    token = _request_link(client, outbox, "ada@example.com")
    assert outbox.last_to("ada@example.com").subject == "Your Glassbowl sign-in link"
    assert "http://localhost:5173/sign-in?token=" in outbox.last_to("ada@example.com").body

    response = client.post("/auth/sign-in/complete", json={"token": token})
    assert response.status_code == 200
    assert response.json()["email"] == "ada@example.com"
    cookie = response.headers["set-cookie"].lower()
    assert "glassbowl_session=" in cookie
    assert "httponly" in cookie and "samesite=lax" in cookie

    assert client.get("/me").json() == response.json()


def test_session_cookie_is_secure_by_default(
    database_url: str, outbox: Outbox, clock: FakeClock
) -> None:
    assert Settings.model_fields["secure_cookies"].default is True  # whatever .env says locally
    settings = Settings(database_url=database_url, secure_cookies=True, log_emails=False)
    app = create_app(settings, email_sender=outbox, clock=clock)
    with TestClient(app, headers={CLIENT_HEADER: "tests"}) as client:
        token = _request_link(client, outbox, "ada@example.com")
        response = client.post("/auth/sign-in/complete", json={"token": token})
    assert "; secure" in response.headers["set-cookie"].lower()


def test_the_app_refuses_to_start_without_an_email_provider() -> None:
    with pytest.raises(RuntimeError, match="email provider"):
        create_app(
            Settings(database_url="postgresql+asyncpg://nobody@127.0.0.1:1/none", log_emails=False)
        )


def test_unsafe_requests_need_the_client_header(sign_in: SignIn) -> None:
    ada = sign_in("ada@example.com")
    del ada.headers[CLIENT_HEADER]
    response = ada.post("/auth/sign-out")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "missing_client_header"
    assert ada.get("/me").status_code == 200  # still signed in; reads don't need the header


def test_a_link_is_redeemed_once_even_concurrently(database_url: str) -> None:
    asyncio.run(_redeem_twice_at_once(database_url))


async def _redeem_twice_at_once(url: str) -> None:
    engine = create_engine(url)
    make_session = create_sessionmaker(engine)
    now = datetime(2027, 4, 1, 9, 0, tzinfo=UTC)
    token_hash = bytes(32)
    async with make_session() as session:
        await SignInTokenRepository(session).add(token_hash, "ada@example.com", now + timedelta(1))
        await session.commit()

    async def redeem() -> str | None:
        async with make_session() as session:
            email = await SignInTokenRepository(session).use(token_hash, now)
            await session.commit()
            return email

    results = await asyncio.gather(*(redeem() for _ in range(8)))
    await engine.dispose()
    assert results.count("ada@example.com") == 1
    assert results.count(None) == 7


def test_emails_are_normalised_to_one_account(sign_in: SignIn) -> None:
    first = sign_in("Ada@Example.com ").get("/me").json()
    second = sign_in("ada@example.com").get("/me").json()
    assert first == second
    assert first["email"] == "ada@example.com"


def test_a_link_works_only_once(client: TestClient, outbox: Outbox) -> None:
    token = _request_link(client, outbox, "ada@example.com")
    assert client.post("/auth/sign-in/complete", json={"token": token}).status_code == 200
    response = client.post("/auth/sign-in/complete", json={"token": token})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_sign_in_link"


def test_a_link_expires(client: TestClient, outbox: Outbox, clock: FakeClock) -> None:
    token = _request_link(client, outbox, "ada@example.com")
    clock.advance(timedelta(minutes=15))
    response = client.post("/auth/sign-in/complete", json={"token": token})
    assert response.status_code == 401


def test_an_unknown_link_is_refused(client: TestClient) -> None:
    response = client.post("/auth/sign-in/complete", json={"token": "made-up"})
    assert response.json()["error"]["code"] == "invalid_sign_in_link"


def test_requesting_a_link_does_not_reveal_whether_an_account_exists(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in("ada@example.com")
    known = client.post("/auth/sign-in", json={"email": "ada@example.com"})
    unknown = client.post("/auth/sign-in", json={"email": "nobody@example.com"})
    assert (known.status_code, known.content) == (unknown.status_code, unknown.content)


def test_an_invalid_email_is_rejected(client: TestClient) -> None:
    assert client.post("/auth/sign-in", json={"email": "not-an-email"}).status_code == 422


def test_without_a_session_the_api_answers_401(client: TestClient) -> None:
    for response in (client.get("/me"), client.get("/events")):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"


def test_sessions_expire(sign_in: SignIn, clock: FakeClock) -> None:
    ada = sign_in("ada@example.com")
    clock.advance(timedelta(days=30))
    assert ada.get("/me").status_code == 401


def test_signing_out_ends_the_session(sign_in: SignIn) -> None:
    ada = sign_in("ada@example.com")
    stolen_cookie = ada.cookies["glassbowl_session"]
    assert ada.post("/auth/sign-out").status_code == 204
    assert ada.get("/me").status_code == 401
    ada.cookies.set("glassbowl_session", stolen_cookie)
    assert ada.get("/me").status_code == 401  # the session is gone server-side, not just the cookie
