import pytest
from app_settings import local_settings
from fakes import Outbox
from fastapi.testclient import TestClient

from glassbowl_server.api.cors import allowed_origins, origin_of
from glassbowl_server.app import create_app
from glassbowl_server.config import AppSettings

APP = "https://glassbowl.app"


def _client(app: AppSettings | None = None) -> TestClient:
    # No lifespan (no ``with``): nothing here touches Postgres.
    settings = local_settings(app=app or AppSettings(url=APP))
    return TestClient(create_app(settings, email_sender=Outbox()))


def _preflight(client: TestClient, origin: str) -> dict[str, str]:
    response = client.options(
        "/auth/sign-in",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-glassbowl-client",
        },
    )
    return dict(response.headers) | {"status": str(response.status_code)}


def test_the_app_origin_may_call_with_credentials() -> None:
    headers = _preflight(_client(), APP)
    assert headers["status"] == "200"
    assert headers["access-control-allow-origin"] == APP
    assert headers["access-control-allow-credentials"] == "true"
    assert "x-glassbowl-client" in headers["access-control-allow-headers"].lower()


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example", "https://www.glassbowl.app", "https://abc.glassbowl.pages.dev"],
)
def test_other_origins_are_refused(origin: str) -> None:
    headers = _preflight(_client(), origin)
    assert headers["status"] == "400"
    assert "access-control-allow-origin" not in headers


def test_error_responses_carry_cors_headers_so_the_app_can_read_them() -> None:
    # Missing the CSRF header: refused by the guard, but still readable by the app.
    response = _client().post("/auth/sign-out", headers={"Origin": APP})
    assert response.status_code == 403
    assert response.headers["access-control-allow-origin"] == APP
    assert "etag" in response.headers["access-control-expose-headers"].lower()


def test_a_too_large_request_is_refused_readably() -> None:
    # The body limit sits inside CORS, so its 413 still reaches the app as an error it can show.
    response = _client().post(
        "/auth/sign-in",
        headers={"Origin": APP, "X-Glassbowl-Client": "web", "Content-Length": str(10**9)},
        content=b"{}",
    )
    assert response.status_code == 413
    assert response.headers["access-control-allow-origin"] == APP


def test_a_simple_request_from_another_origin_gets_no_cors_headers() -> None:
    with (
        _client() as client
    ):  # the lifespan sets up the (unreachable) database; no cookie, no query
        response = client.get("/me", headers={"Origin": "https://evil.example"})
    assert response.status_code == 401
    assert "access-control-allow-origin" not in response.headers


def test_a_signed_out_me_from_the_app_is_readable() -> None:
    with _client() as client:
        response = client.get("/me", headers={"Origin": APP})
    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == APP
    assert response.headers["access-control-allow-credentials"] == "true"
    exposed = response.headers["access-control-expose-headers"].lower()
    assert {"etag", "date"} <= {h.strip() for h in exposed.split(",")}


@pytest.mark.parametrize(
    ("path", "status"),
    [("/health", 200), ("/health/database", 503), ("/public/events/not-an-id", 422)],
)
@pytest.mark.parametrize("origin", [APP, "https://abc.glassbowl.pages.dev", None])
def test_public_paths_answer_every_origin_alike(path: str, status: int, origin: str | None) -> None:
    """Cloudflare caches them and ignores ``Vary: Origin``: one header must suit everyone. The
    database is unreachable here, and those answers must be readable too."""
    headers = {"Origin": origin} if origin else {}
    with _client() as client:
        response = client.get(path, headers=headers)

    assert response.status_code == status
    assert response.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in response.headers
    assert "origin" not in response.headers.get("vary", "").lower()
    assert "etag" in response.headers["access-control-expose-headers"].lower()


def test_the_version_polls_preflight_is_answered_for_anyone() -> None:
    """It sends ``If-None-Match`` itself, which browsers preflight."""
    with _client() as client:
        response = client.options(
            "/public/events/e1/version",
            headers={
                "Origin": APP,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "if-none-match",
            },
        )

    assert response.status_code == 204
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers["access-control-allow-headers"] == "If-None-Match"


def test_extra_origins_are_added_after_the_app() -> None:
    settings = local_settings(
        app=AppSettings(
            url="http://localhost:5173/",
            extra_cors_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        )
    )
    assert allowed_origins(settings) == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_origin_of_needs_an_absolute_url() -> None:
    assert origin_of("https://glassbowl.app/sign-in?x=1") == APP
    with pytest.raises(ValueError, match="not an absolute URL"):
        origin_of("glassbowl.app")
