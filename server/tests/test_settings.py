"""Reading settings from the environment, grouped and unprefixed."""

import pytest
from app_settings import LOCAL

from glassbowl_server.config import Settings

LOCAL_DB = "postgresql+asyncpg://app@localhost/glassbowl"


@pytest.mark.parametrize("name", ["EMAIL", "PROXY", "APP", "LIMITS"])
def test_a_variable_named_after_a_whole_group_is_ignored(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Common variables such as EMAIL (git's fallback author address) mustn't stop the app."""
    monkeypatch.setenv("DATABASE_URL", LOCAL_DB)
    monkeypatch.setenv(name, "not a group")
    assert Settings(_env_file=None).database.url.unicode_string() == LOCAL_DB


def test_a_group_field_is_read_from_its_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", LOCAL_DB)
    monkeypatch.setenv("EMAIL_SENDER", "Raffles <raffles@example.com>")
    assert Settings(_env_file=None).email.sender == "Raffles <raffles@example.com>"


def test_the_test_helper_pins_every_group_but_the_database() -> None:
    """``local_settings`` must give every group, or a new one would read ``.env`` in tests."""
    assert set(LOCAL) == set(Settings.model_fields) - {"database"}
