"""CORS, two ways.

- The web app runs on its own origin (``glassbowl.app``) and calls the API
  (``api.glassbowl.app``) with the session cookie. Only the app's origins may read those
  responses; any other site's requests are still sent by the browser, which is why unsafe
  methods also need the CSRF header (see ``csrf.py``).
- The public live view and ``/health`` are for anyone and need no cookie, so they answer
  ``Access-Control-Allow-Origin: *`` whoever asks. The same header for every origin is what lets
  Cloudflare cache them: its cache ignores ``Vary: Origin``, so a header echoing the first
  caller's origin would be served to everyone for a year.
"""

from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from glassbowl_server.config import Settings

ALLOWED_HEADERS = ["Content-Type", "X-Glassbowl-Client", "If-None-Match", "Last-Event-ID"]
EXPOSED_HEADERS = ["ETag", "Content-Disposition", "Date"]
"""``Date`` lets the presenter window count down by the server's clock, not the projector PC's."""
PREFLIGHT_MAX_AGE = 600

PUBLIC_PATHS = ("/public/", "/health")
"""Read by anyone, without credentials: the live view, its results and bundles, and ``/health``
for the wake screen (on preview deployments too, which the app's CORS refuses)."""
_PUBLIC_PREFLIGHT = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD",
    "Access-Control-Allow-Headers": "If-None-Match",  # the version poll's conditional request
    "Access-Control-Max-Age": str(PREFLIGHT_MAX_AGE),
}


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


class PublicCors:
    """``*`` for ``PUBLIC_PATHS``, ahead of the app's CORS: the request goes on without its
    ``Origin``, so the credentialed CORS below neither echoes it nor adds ``Vary: Origin``."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(PUBLIC_PATHS):
            await self.app(scope, receive, send)
            return
        if scope["method"] == "OPTIONS":
            await Response(status_code=204, headers=_PUBLIC_PREFLIGHT)(scope, receive, send)
            return

        async def send_for_anyone(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Access-Control-Allow-Origin"] = "*"
                headers["Access-Control-Expose-Headers"] = ", ".join(EXPOSED_HEADERS)
                _drop_origin_from_vary(headers)
            await send(message)

        headers = [(name, value) for name, value in scope["headers"] if name != b"origin"]
        await self.app({**scope, "headers": headers}, receive, send_for_anyone)


def install_cors(app: FastAPI, settings: Settings) -> None:
    """Add last, so it's the outermost of our middleware: preflights are answered before the
    CSRF check, and our error responses (403, 413, domain errors) carry the CORS headers. An
    unhandled exception's 500 comes from Starlette's outer error middleware and doesn't.
    ``PublicCors`` goes outside it."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins(settings),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=ALLOWED_HEADERS,
        expose_headers=EXPOSED_HEADERS,
        max_age=PREFLIGHT_MAX_AGE,
    )
    app.add_middleware(PublicCors)


def _drop_origin_from_vary(headers: MutableHeaders) -> None:
    """The app's CORS adds ``Vary: Origin`` to every answer; here the answer is the same for
    every origin, and browsers would otherwise cache it once per origin."""
    kept = [v.strip() for v in headers.get("vary", "").split(",") if v.strip().lower() != "origin"]
    if "vary" in headers:
        del headers["vary"]
    if kept:
        headers["Vary"] = ", ".join(kept)
