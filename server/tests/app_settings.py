"""Settings for apps under test, independent of the developer's ``.env``."""

from typing import TypedDict, Unpack

from pydantic import SecretStr

from glassbowl_server.config import (
    AppSettings,
    AuthSettings,
    DatabaseSettings,
    DrawSettings,
    EmailSettings,
    LimitSettings,
    LiveSettings,
    PolarSettings,
    ProxySettings,
    RetentionSettings,
    Settings,
)

TEST_SIGN_IN_CODE_KEY = SecretStr("test sign-in code key")

UNREACHABLE_DATABASE = "postgresql+asyncpg://nobody@127.0.0.1:1/none"
"""Port 1 on localhost refuses connections at once: for apps that never touch Postgres."""


class Groups(TypedDict, total=False):
    app: AppSettings
    auth: AuthSettings
    draws: DrawSettings
    live: LiveSettings
    retention: RetentionSettings
    email: EmailSettings
    polar: PolarSettings
    limits: LimitSettings
    proxy: ProxySettings


LOCAL: Groups = {
    "app": AppSettings(),
    "auth": AuthSettings(secure_cookies=False, sign_in_code_key=TEST_SIGN_IN_CODE_KEY),
    "draws": DrawSettings(resolver_enabled=False),
    "live": LiveSettings(),
    "retention": RetentionSettings(),
    "email": EmailSettings(),
    "polar": PolarSettings(),
    "limits": LimitSettings(),
    "proxy": ProxySettings(),
}
"""Every group but the database, as on a developer's machine: plain HTTP, and no resolver task
(tests call it). Giving them all means nothing comes from ``.env`` or the environment, which
``just`` loads ``.env`` into."""


def local_settings(database_url: str = UNREACHABLE_DATABASE, **groups: Unpack[Groups]) -> Settings:
    """``LOCAL`` settings on ``database_url``, with ``groups`` replacing whole groups."""
    return Settings(
        _env_file=None,
        database=DatabaseSettings(url=database_url),
        **(LOCAL | groups),
    )
