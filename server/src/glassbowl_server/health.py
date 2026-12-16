"""Liveness and database check, for Render's health check and local runs."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from glassbowl_server.db import SessionDep

router = APIRouter()

PUBLIC = {"Access-Control-Allow-Origin": "*"}
"""Any page may read whether the API is up: the web app's wake screen needs it on preview
deployments too, which CORS otherwise refuses. No cookie is read, so ``*`` gives nothing away."""


@router.get("/health")
async def health(session: SessionDep) -> JSONResponse:
    """200 when the app can query Postgres, 503 when it can't."""
    try:
        await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return JSONResponse(
            {"status": "unavailable", "database": "unreachable"}, status_code=503, headers=PUBLIC
        )
    return JSONResponse({"status": "ok", "database": "ok"}, headers=PUBLIC)
