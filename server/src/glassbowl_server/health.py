"""Liveness and database check, for Render's health check and local runs."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from glassbowl_server.db import SessionDep

router = APIRouter()


@router.get("/health")
async def health(session: SessionDep) -> JSONResponse:
    """200 when the app can query Postgres, 503 when it can't."""
    try:
        await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return JSONResponse({"status": "unavailable", "database": "unreachable"}, status_code=503)
    return JSONResponse({"status": "ok", "database": "ok"})
