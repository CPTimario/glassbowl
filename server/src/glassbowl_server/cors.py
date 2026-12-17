"""CORS for the web app, which runs on its own origin (``glassbowl.app``) and calls the API
(``api.glassbowl.app``) with the session cookie. Only the app's origins may read responses
with credentials; any other site's requests are still sent by the browser, which is why
unsafe methods also need the CSRF header (see ``csrf.py``)."""

from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from glassbowl_server.config import Settings

ALLOWED_HEADERS = ["Content-Type", "X-Glassbowl-Client", "If-None-Match", "Last-Event-ID"]
EXPOSED_HEADERS = ["ETag", "Content-Disposition", "Date"]
"""``Date`` lets the presenter window count down by the server's clock, not the projector PC's."""
PREFLIGHT_MAX_AGE = 600


def origin_of(url: str) -> str:
    """``https://glassbowl.app/some/path`` → ``https://glassbowl.app``."""
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        raise ValueError(f"not an absolute URL: {url!r}")
    return f"{parts.scheme}://{parts.netloc}"


def allowed_origins(settings: Settings) -> list[str]:
    """The app's own origin, then any extra ones configured (a local dev server, say)."""
    origins = [origin_of(settings.app.url), *map(origin_of, settings.app.extra_cors_origins)]
    return list(dict.fromkeys(origins))


def install_cors(app: FastAPI, settings: Settings) -> None:
    """Add last, so it's the outermost of our middleware: preflights are answered before the
    CSRF check, and our error responses (403, 413, domain errors) carry the CORS headers. An
    unhandled exception's 500 comes from Starlette's outer error middleware and doesn't."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins(settings),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=ALLOWED_HEADERS,
        expose_headers=EXPOSED_HEADERS,
        max_age=PREFLIGHT_MAX_AGE,
    )
