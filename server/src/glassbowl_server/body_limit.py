"""A cap on request bodies, checked before anything reads them.

FastAPI parses a multipart form, spooling uploads to disk, before any dependency (sign-in, role
checks) runs. Without a cap here, anyone could send a body of any size. Requests declaring a larger
Content-Length are refused at once; bodies without one are counted as they stream in.
"""

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodySizeLimit:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.max_bytes:
            await self._refuse(send)
            return

        received = 0
        exceeded = False

        async def counting_receive() -> Message:
            # Past the limit, the body simply ends; whatever the app then answers is replaced by
            # the 413 below. (Raising instead doesn't work: FastAPI turns errors while reading a
            # body into its own 400.)
            nonlocal received, exceeded
            if exceeded:
                return {"type": "http.request", "body": b"", "more_body": False}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    exceeded = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def replacing_send(message: Message) -> None:
            if not exceeded:
                await send(message)
            elif message["type"] == "http.response.start":
                await self._refuse(send)

        await self.app(scope, counting_receive, replacing_send)

    async def _refuse(self, send: Send) -> None:
        limit = self.max_bytes // (1024 * 1024)
        body = json.dumps(
            {"error": {"code": "too_large", "message": f"requests can be at most {limit} MB"}}
        ).encode()
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ]
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": body})
