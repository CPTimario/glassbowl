"""Alembic environment: runs migrations over the app's async engine."""

import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from glassbowl_server import models  # noqa: F401  (registers the tables on Base.metadata)
from glassbowl_server.config import Settings
from glassbowl_server.db import Base, create_engine

target_metadata = Base.metadata


def _database_url() -> str:
    # A URL set on the config (tests do this) wins over the environment.
    url = context.config.get_main_option("sqlalchemy.url")
    if url:
        return url
    settings = Settings()
    return str(settings.database.migration_url or settings.database.url)


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    engine = create_engine(_database_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=_database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(_run_online())
