import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from glassbowl_server.errors import (
    STATUS_CODES,
    BeaconUnavailableError,
    ConflictError,
    DomainError,
    ForbiddenError,
    NotFoundError,
    install_error_handlers,
    report_unexpected_errors,
)


class _StaleVersionError(ConflictError):
    code = "stale_version"


def _client_raising(error: DomainError) -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise error

    return TestClient(app)


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (NotFoundError("no such event"), 404, "not_found"),
        (ForbiddenError("operators can't edit the list"), 403, "forbidden"),
        (ConflictError("batch 2 is already committed"), 409, "conflict"),
        (BeaconUnavailableError("drand did not answer"), 503, "beacon_unavailable"),
        (_StaleVersionError("someone else drew first"), 409, "stale_version"),
        (DomainError("unmapped"), 500, "domain_error"),
    ],
)
def test_domain_errors_map_to_status_codes(error: DomainError, status: int, code: str) -> None:
    response = _client_raising(error).get("/boom")
    assert response.status_code == status
    assert response.json() == {"error": {"code": code, "message": error.message}}


def test_every_domain_error_in_the_module_is_mapped() -> None:
    assert set(DomainError.__subclasses__()) == set(STATUS_CODES)


def test_a_bug_answers_500_with_a_reference_that_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = FastAPI()
    install_error_handlers(app)
    app.middleware("http")(report_unexpected_errors)

    @app.get("/bug")
    async def bug() -> None:
        raise RuntimeError("a bug")

    response = TestClient(app).get("/bug")
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    reference = error["details"]["reference"]
    assert len(reference) == 9 and reference[4] == "-"
    assert reference in caplog.text
