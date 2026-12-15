"""The FastAPI application factory. Run with ``just serve``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from glassbowl_server import health
from glassbowl_server.api import auth, events
from glassbowl_server.clock import Clock, system_clock
from glassbowl_server.config import Settings
from glassbowl_server.csrf import require_client_header
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.email import EmailSender, LogEmailSender
from glassbowl_server.errors import install_error_handlers


def create_app(
    settings: Settings | None = None,
    *,
    email_sender: EmailSender | None = None,
    clock: Clock = system_clock,
) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(str(settings.database_url))
        app.state.sessionmaker = create_sessionmaker(engine)
        yield
        await engine.dispose()

    app = FastAPI(title="Glassbowl", lifespan=lifespan)
    app.state.settings = settings
    app.state.email_sender = email_sender or _default_email_sender(settings)
    app.state.clock = clock
    install_error_handlers(app)
    app.middleware("http")(require_client_header)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(events.router)
    return app


def _default_email_sender(settings: Settings) -> EmailSender:
    if settings.log_emails:
        return LogEmailSender()
    raise RuntimeError(
        "no email provider is configured; set GLASSBOWL_LOG_EMAILS=true for local development"
    )
