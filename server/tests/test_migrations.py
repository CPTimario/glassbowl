import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_migrations_form_a_single_chain(alembic_config: Config) -> None:
    assert len(ScriptDirectory.from_config(alembic_config).get_heads()) == 1


@pytest.mark.db
def test_migrations_upgrade_and_downgrade(
    alembic_config: Config, migrated_database_url: str
) -> None:
    alembic_config.set_main_option("sqlalchemy.url", migrated_database_url)
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")


@pytest.mark.db
def test_models_match_the_migrations(alembic_config: Config, migrated_database_url: str) -> None:
    alembic_config.set_main_option("sqlalchemy.url", migrated_database_url)
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)  # raises if autogenerate would emit any operation
