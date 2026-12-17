"""Reading settings from GB_-prefixed, grouped environment variables."""

import pytest
from app_settings import LOCAL

from glassbowl_server.config import Settings

OURS = "postgresql+asyncpg://app@localhost/glassbowl"


def test_a_group_field_is_read_from_its_prefixed_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GB_DATABASE_URL", OURS)
    monkeypatch.setenv("GB_EMAIL_SENDER", "Raffles <raffles@example.com>")
    assert Settings(_env_file=None).email.sender == "Raffles <raffles@example.com>"


def test_other_tools_variables_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """A shell's DATABASE_URL from another project, the Stripe CLI's STRIPE_API_KEY or git's
    EMAIL mustn't reach the app."""
    monkeypatch.setenv("GB_DATABASE_URL", OURS)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://someone@elsewhere/theirs")
    monkeypatch.setenv("STRIPE_API_KEY", "sk_live_not_ours")
    monkeypatch.setenv("EMAIL", "me@example.com")
    settings = Settings(_env_file=None)
    assert settings.database.url.unicode_string() == OURS
    assert settings.stripe.api_key is None


def test_the_test_helper_pins_every_group_but_the_database() -> None:
    """``local_settings`` must give every group, or a new one would read ``.env`` in tests."""
    assert set(LOCAL) == set(Settings.model_fields) - {"database"}
