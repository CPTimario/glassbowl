"""Settings, read from the environment (prefix ``GLASSBOWL_``) or a local ``.env`` file."""

from datetime import timedelta

from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GLASSBOWL_", env_file=".env", extra="ignore")

    database_url: PostgresDsn
    """Async SQLAlchemy URL the app connects with (required). Its login is a member of the
    ``glassbowl_app`` role, which can't change the audit log. Locally it comes from ``.env``."""

    migration_database_url: PostgresDsn | None = None
    """URL for migrations, as the schema owner; defaults to ``database_url``."""

    app_url: str = "http://localhost:5173"
    """Where the web app runs: sign-in links point at ``{app_url}/sign-in?token=...``."""

    sign_in_link_lifetime: timedelta = timedelta(minutes=15)
    session_lifetime: timedelta = timedelta(days=30)

    secure_cookies: bool = True
    """Send the session cookie over HTTPS only. Turn off only for local HTTP."""

    log_emails: bool = False
    """Write outgoing email, sign-in links included, to the log instead of sending it. Local
    development only: anyone who can read the log could sign in as anyone."""
