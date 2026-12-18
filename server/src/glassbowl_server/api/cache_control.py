"""``Cache-Control: no-store`` on every response that doesn't set its own.

Cloudflare sits in front of the API and caches some responses by file extension, ``.csv`` among
them, whatever the cookie: a CSV export without a ``Cache-Control`` header could be served from
the edge to someone else. Routes meant to be cached (the public live views, logos) say so
themselves; everything else, per user or not, is never stored.
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

NO_STORE = "no-store"


class NoStoreByDefault:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_default(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if "cache-control" not in headers:
                    headers["Cache-Control"] = NO_STORE
            await send(message)

        await self.app(scope, receive, send_with_default)
