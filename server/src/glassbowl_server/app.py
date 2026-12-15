"""The FastAPI application factory. Run with ``just serve``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from glassbowl_server import health
from glassbowl_server.config import Settings
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.errors import install_error_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(str(settings.database_url))
        app.state.sessionmaker = create_sessionmaker(engine)
        yield
        await engine.dispose()

    app = FastAPI(title="Glassbowl", lifespan=lifespan)
    install_error_handlers(app)
    app.include_router(health.router)
    return app
