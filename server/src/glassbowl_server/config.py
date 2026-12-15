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

    listen_database_url: PostgresDsn | None = None
    """URL for the live stream's ``LISTEN`` connection; defaults to ``database_url``. ``LISTEN``
    needs a session-level connection, so with Neon this is the direct endpoint, not the pooler."""

    app_url: str = "http://localhost:5173"
    """Where the web app runs: sign-in links point at ``{app_url}/sign-in?token=...``."""

    sign_in_link_lifetime: timedelta = timedelta(minutes=15)
    session_lifetime: timedelta = timedelta(days=30)

    beacon_lead: timedelta = timedelta(seconds=10)
    """How far ahead a commitment's drand round is: enough to log and publish the commitment
    before anyone can know the randomness."""

    beacon_unavailable_after: timedelta = timedelta(minutes=2)
    """How long after its round is due a batch waits for drand before it is voided."""

    resolver_interval: timedelta = timedelta(seconds=1)
    """How often the resolver retries while a due batch is waiting for its beacon. With nothing
    pending it doesn't poll at all (see ``draws/resolver.py``)."""

    version_cache_ttl: timedelta = timedelta(seconds=1)
    """How long each event's public version is held in memory between database reads."""

    resolver_enabled: bool = True
    """Run the in-process task that resolves due batches. Tests turn it off and call it."""

    secure_cookies: bool = True
    """Send the session cookie over HTTPS only. Turn off only for local HTTP."""

    log_emails: bool = False
    """Write outgoing email, sign-in links included, to the log instead of sending it. Local
    development only: anyone who can read the log could sign in as anyone."""
