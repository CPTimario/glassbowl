"""Cross-site request forgery guard.

The web app and the API share a site, so a SameSite=Lax cookie alone doesn't stop a page elsewhere
on the site from posting a form to the API. JSON bodies already need a CORS preflight, but bodyless
requests (sign-out, and later voids or redraws) don't. So every unsafe request must carry the
``X-Glassbowl-Client`` header, which a plain form can't set and a cross-origin script can't send
without a preflight.

Stripe's webhook is the exception: Stripe can't send the header, and it needs none, because the
webhook acts only on deliveries carrying Stripe's signature, never on a cookie.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

CLIENT_HEADER = "X-Glassbowl-Client"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SIGNED_PATHS = frozenset({"/stripe/webhook"})  # api/payments.py WEBHOOK_PATH
"""Requests authorised by a signature over their body instead of the session cookie."""


async def require_client_header(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if (
        request.method in SAFE_METHODS
        or request.headers.get(CLIENT_HEADER)
        or request.url.path in SIGNED_PATHS
    ):
        return await call_next(request)
    body = {
        "error": {"code": "missing_client_header", "message": f"send the {CLIENT_HEADER} header"}
    }
    return JSONResponse(body, status_code=403)
