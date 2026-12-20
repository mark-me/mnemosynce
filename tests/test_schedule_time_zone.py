"""Schedules run, and times are shown, in the server's time zone.

Covers the zone from TZ, UTC as the fallback, the fire times of a schedule in
local time around the change to and from summer time, and the times on the
schedule page, in a missed-run warning and in the report email.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from backup_server.database import LogDB
from backup_server.email_report import describe_notices
from config.config import TestConfig
from tests.conftest import set_time_zone
from web.app import create_app
from web.clock import server_zone, show_unix, zone_name
from web.missed_runs import last_fire_time, missed_run_warnings
from web.scheduler import cron_trigger

AMSTERDAM = ZoneInfo("Europe/Amsterdam")


def _local(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=AMSTERDAM)


def _next_fires(cron: str, after: datetime, count: int) -> list[datetime]:
    trigger = cron_trigger(cron)
    fires, previous, now = [], None, after
    for _ in range(count):
        fire = trigger.get_next_fire_time(previous, now)
        fires.append(fire)
        previous = now = fire
    return fires


@pytest.fixture
def amsterdam(monkeypatch):
    set_time_zone(monkeypatch, "Europe/Amsterdam")


# ---------------------------------------------------------------------------
# The zone
# ---------------------------------------------------------------------------

def test_the_zone_comes_from_tz(amsterdam):
    assert zone_name() == "Europe/Amsterdam"


def test_utc_is_called_utc(monkeypatch):
    set_time_zone(monkeypatch, "Etc/UTC")
    assert zone_name() == "UTC"


def test_an_unknown_zone_falls_back_to_utc(monkeypatch):
    set_time_zone(monkeypatch, "Nowhere/Atlantis")
    assert server_zone() == UTC
    assert zone_name() == "UTC"


# ---------------------------------------------------------------------------
# When a schedule runs
# ---------------------------------------------------------------------------

def test_a_schedule_runs_at_its_local_time_in_winter_and_summer(amsterdam):
    winter = _next_fires("0 2 * * *", _local("2026-12-20T12:00"), 1)[0]
    summer = _next_fires("0 2 * * *", _local("2027-07-01T12:00"), 1)[0]
    assert (winter.hour, winter.utcoffset().total_seconds()) == (2, 3600)
    assert (summer.hour, summer.utcoffset().total_seconds()) == (2, 7200)
    assert winter.astimezone(UTC).hour == 1
    assert summer.astimezone(UTC).hour == 0


def test_without_a_zone_a_schedule_runs_in_utc():
    fire = _next_fires("0 2 * * *", datetime(2026, 12, 20, 12, tzinfo=UTC), 1)[0]
    assert fire == datetime(2026, 12, 21, 2, tzinfo=UTC)


def test_a_time_that_summer_time_skips_runs_once_an_hour_later(amsterdam):
    """02:30 does not exist on the night the clock moves forward."""
    fires = _next_fires("30 2 * * *", _local("2027-03-27T12:00"), 2)
    assert fires[0].astimezone(UTC) == datetime(2027, 3, 28, 1, 30, tzinfo=UTC)  # 03:30 CEST
    assert fires[1].astimezone(UTC) == datetime(2027, 3, 29, 0, 30, tzinfo=UTC)  # 02:30 CEST


def test_a_time_that_happens_twice_when_summer_time_ends_runs_twice(amsterdam):
    """02:30 comes twice on the night the clock moves back."""
    fires = _next_fires("30 2 * * *", _local("2027-10-30T12:00"), 3)
    assert [f.astimezone(UTC) for f in fires] == [
        datetime(2027, 10, 31, 0, 30, tzinfo=UTC),  # 02:30 CEST
        datetime(2027, 10, 31, 1, 30, tzinfo=UTC),  # 02:30 CET
        datetime(2027, 11, 1, 1, 30, tzinfo=UTC),
    ]


def test_a_missed_run_is_found_at_its_local_time(amsterdam):
    went_down = _local("2026-12-19T12:00").timestamp()
    now = _local("2026-12-20T12:00").timestamp()
    assert last_fire_time("0 2 * * *", went_down, now) == _local("2026-12-20T02:00").timestamp()


# ---------------------------------------------------------------------------
# Times shown
# ---------------------------------------------------------------------------

def test_a_time_is_shown_with_the_abbreviation_of_its_zone(amsterdam):
    assert show_unix(_local("2026-12-20T02:00").timestamp()) == "2026-12-20 02:00 CET"
    assert show_unix(_local("2027-07-01T02:00").timestamp()) == "2027-07-01 02:00 CEST"


def test_in_utc_a_time_says_utc():
    assert show_unix(datetime(2026, 12, 20, 2, tzinfo=UTC).timestamp()) == "2026-12-20 02:00 UTC"


def test_a_missed_run_warning_shows_the_local_time(amsterdam, tmp_path):
    db_path = tmp_path / "log.db"
    with LogDB(db_path) as log_db:
        log_db.add_missed_run("Home", _local("2026-12-20T02:00").timestamp(), "down")
    assert missed_run_warnings(db_path)[0]["when"] == "2026-12-20 02:00 CET"


def test_the_report_email_shows_the_local_time(amsterdam):
    notice = {"kind": "missed", "task": "Home", "dt": _local("2026-12-20T02:00").timestamp(),
              "detail": "down"}
    assert describe_notices([notice])[0]["when"] == "2026-12-20 02:00 CET"


def test_the_schedule_pages_name_the_zone(amsterdam, tmp_path, monkeypatch):
    cfg = TestConfig()
    cfg.DATA_ROOT = tmp_path
    cfg.CONFIG_PATH = tmp_path / "backup_config.yml"
    cfg.DB_PATH = tmp_path / "log.db"
    cfg.SSH_KEY_DIR = tmp_path / "ssh"
    cfg.SSH_KEY_DIR.mkdir()
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda *a, **k: True)
    monkeypatch.setattr("web.routes.schedule._check_gmail", lambda app: None)
    client = create_app(cfg).test_client()

    page = client.get("/schedule/").get_data(as_text=True)
    assert "<strong>Europe/Amsterdam</strong>" in page
    assert "UTC" not in page
