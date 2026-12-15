"""Settings, read from the environment (prefix ``GLASSBOWL_``) or a local ``.env`` file."""

from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GLASSBOWL_", env_file=".env", extra="ignore")

    database_url: PostgresDsn = PostgresDsn(
        "postgresql+asyncpg://glassbowl:glassbowl@localhost:5432/glassbowl"
    )
    """Async SQLAlchemy URL. The default matches the Docker Compose database."""
