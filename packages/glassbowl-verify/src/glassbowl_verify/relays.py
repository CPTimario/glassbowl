"""Fetching from drand's relays, for a command-line tool: each answer is capped in size and has
a deadline for the whole request, so a relay that drips bytes or never stops can't hang it."""

import threading
import urllib.request

MAX_BODY = 64 * 1024
"""A beacon is about 300 bytes."""


def fetch(url: str, timeout: float) -> bytes:
    """GET ``url``, raising ``TimeoutError`` after ``timeout`` seconds in all, and ``ValueError``
    for an answer over ``MAX_BODY``."""
    outcome: dict[str, bytes | BaseException] = {}

    def get() -> None:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "glassbowl-verify"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                outcome["body"] = response.read(MAX_BODY + 1)
        except BaseException as error:  # handed to the caller below
            outcome["error"] = error

    worker = threading.Thread(target=get, daemon=True)  # left behind if it overruns
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise TimeoutError(f"no complete answer within {timeout:g}s")
    error = outcome.get("error")
    if isinstance(error, BaseException):
        raise error
    body = outcome["body"]
    assert isinstance(body, bytes)
    if len(body) > MAX_BODY:
        raise ValueError(f"answer over {MAX_BODY} bytes")
    return body
