"""``/health`` for Render's health check, the keep-alive Worker and the web app's wake screen,
and ``/health/database`` for checking Postgres by hand.

``/health`` never touches Postgres: it's pinged every 10 minutes around the clock, and a query
would keep Neon's free compute from ever sleeping (100 compute-hours a month).
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

router = APIRouter()

NO_STORE = {"Cache-Control": "no-store"}
"""Never cached, so a ping always reaches the instance and keeps it awake. Any page may read
the answers (``cors.PublicCors``)."""


@router.api_route("/health", methods=["GET", "HEAD"])
async def health() -> JSONResponse:
    """200 whenever the app is serving."""
    return JSONResponse({"status": "ok"}, headers=NO_STORE)


@router.get("/health/database")
async def database_health(request: Request) -> JSONResponse:
    """200 when the app can query Postgres, 503 when it can't. Wakes Neon's compute if it's
    asleep, so nothing pings it on a schedule.

    Its own session, not ``SessionDep``: a check isn't someone using the app, so it mustn't
    start the retention sweep (``db.get_session``)."""
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    try:
        async with sessionmaker() as session:
            await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return JSONResponse(
            {"status": "unavailable", "database": "unreachable"}, status_code=503, headers=NO_STORE
        )
    return JSONResponse({"status": "ok", "database": "ok"}, headers=NO_STORE)
