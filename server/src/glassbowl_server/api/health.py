"""Liveness and database check, for Render's health check and local runs."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

router = APIRouter()

PUBLIC = {"Access-Control-Allow-Origin": "*"}
"""Any page may read whether the API is up: the web app's wake screen needs it on preview
deployments too, which CORS otherwise refuses. No cookie is read, so ``*`` gives nothing away."""


@router.get("/health")
async def health(request: Request) -> JSONResponse:
    """200 when the app can query Postgres, 503 when it can't.

    Its own session, not ``SessionDep``: a keep-alive ping isn't someone using the app, so it
    mustn't start the retention sweep (``db.get_session``)."""
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    try:
        async with sessionmaker() as session:
            await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return JSONResponse(
            {"status": "unavailable", "database": "unreachable"}, status_code=503, headers=PUBLIC
        )
    return JSONResponse({"status": "ok", "database": "ok"}, headers=PUBLIC)
