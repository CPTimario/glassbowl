"""Domain errors and the one place they become HTTP responses.

Services raise these; routes never build error responses themselves. Every response has the body
``{"error": {"code": ..., "message": ...}}``.
"""

from typing import ClassVar

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class DomainError(Exception):
    """Base for errors a client can act on. ``code`` is stable; the message is for people."""

    code: ClassVar[str] = "domain_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnauthenticatedError(DomainError):
    """No valid session: the caller has to sign in."""

    code = "unauthenticated"


class InvalidSignInLinkError(UnauthenticatedError):
    """The sign-in link is unknown, used already or expired."""

    code = "invalid_sign_in_link"


class NotFoundError(DomainError):
    """Also what a caller gets for another tenant's resources, so their existence doesn't leak."""

    code = "not_found"


class ForbiddenError(DomainError):
    """The caller's role on the event doesn't allow this."""

    code = "forbidden"


class ConflictError(DomainError):
    """The request clashes with the current state, e.g. drawing out of sequence."""

    code = "conflict"


class BeaconUnavailableError(DomainError):
    """drand couldn't be reached in time; the batch is voided and can be recommitted."""

    code = "beacon_unavailable"


STATUS_CODES: dict[type[DomainError], int] = {
    UnauthenticatedError: 401,
    NotFoundError: 404,
    ForbiddenError: 403,
    ConflictError: 409,
    BeaconUnavailableError: 503,
}


def status_code_for(error: DomainError) -> int:
    """The status of the nearest mapped class, so subclasses inherit their parent's status."""
    for cls in type(error).__mro__:
        if cls in STATUS_CODES:
            return STATUS_CODES[cls]
    return 500


async def _handle_domain_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    body = {"error": {"code": error.code, "message": error.message}}
    return JSONResponse(body, status_code=status_code_for(error))


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _handle_domain_error)
