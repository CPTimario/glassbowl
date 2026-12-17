"""The stand-in beacons for local development."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from app_settings import local_settings
from fakes import FakeClock

from glassbowl_draw.drand import BeaconUnavailableError, round_at, round_time
from glassbowl_server import app as app_module
from glassbowl_server.config import AppSettings, AuthSettings, DrawSettings, Settings
from glassbowl_server.draws.beacons import DrandBeaconSource, FixtureBeaconSource


def test_fixture_beacons_come_out_on_drands_schedule() -> None:
    clock = FakeClock(datetime(2027, 4, 1, 9, 0, tzinfo=UTC))
    source = FixtureBeaconSource(clock)
    latest = asyncio.run(source.latest_round())
    assert latest == round_at(clock.now.timestamp())
    beacon = asyncio.run(source.fetch(latest))
    assert beacon.randomness == FixtureBeaconSource.randomness(latest)
    assert len(beacon.randomness) == 32 and beacon.signature == bytes(48)
    with pytest.raises(BeaconUnavailableError):
        asyncio.run(source.fetch(latest + 1))
    clock.now = datetime.fromtimestamp(round_time(latest + 1), UTC) + timedelta(milliseconds=1)
    assert asyncio.run(source.fetch(latest + 1)).round == latest + 1
    assert FixtureBeaconSource.randomness(latest) != FixtureBeaconSource.randomness(latest + 1)


def test_the_app_draws_against_drand_unless_told_otherwise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GB_DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    clock = FakeClock()
    assert isinstance(app_module._default_beacon_source(Settings(), clock), DrandBeaconSource)
    local = local_settings(draws=DrawSettings(fixture_beacons=True))
    assert isinstance(app_module._default_beacon_source(local, clock), FixtureBeaconSource)


@pytest.mark.parametrize(
    ("auth", "app"),
    [
        (AuthSettings(secure_cookies=True), AppSettings()),
        (AuthSettings(secure_cookies=False), AppSettings(url="https://glassbowl.app")),
    ],
    ids=["secure cookies", "https app"],
)
def test_fixture_beacons_are_refused_where_the_app_looks_deployed(
    auth: AuthSettings, app: AppSettings
) -> None:
    with pytest.raises(ValueError, match="GB_DRAWS_FIXTURE_BEACONS is for local development only"):
        local_settings(draws=DrawSettings(fixture_beacons=True), auth=auth, app=app)
