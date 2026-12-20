"""The weekday of a cron expression means what it means in cron: 0 and 7 are Sunday.

APScheduler counts weekdays from Monday; ``cron_weekdays`` turns the cron field
into day names, which both read the same.
"""

from datetime import UTC, datetime, timedelta

import pytest

from web.routes.schedule import _validate_cron
from web.scheduler import cron_trigger, cron_weekdays


@pytest.mark.parametrize(
    ("field", "days"),
    [
        ("*", "*"),
        ("0", "sun"),
        ("7", "sun"),
        ("1-5", "mon,tue,wed,thu,fri"),
        ("mon-fri", "mon,tue,wed,thu,fri"),
        ("5-7", "sun,fri,sat"),
        ("fri-sun", "sun,fri,sat"),
        ("0-6", "*"),
        ("*/2", "sun,tue,thu,sat"),
        ("1-5/2", "mon,wed,fri"),
        ("sun,sat", "sun,sat"),
        ("SUN", "sun"),
    ],
)
def test_cron_weekdays_as_day_names(field, days):
    assert cron_weekdays(field) == days


@pytest.mark.parametrize("field", ["8", "6-1", "x", "*/0", "mon/2x", ""])
def test_a_field_cron_does_not_know_is_refused(field):
    with pytest.raises(ValueError):
        cron_weekdays(field)


def _fire_days(cron: str, count: int = 7) -> list[str]:
    trigger = cron_trigger(cron)
    now = datetime(2026, 12, 20, tzinfo=UTC)  # a Sunday
    days, fire = [], None
    for _ in range(count):
        fire = trigger.get_next_fire_time(fire, now)
        days.append(fire.strftime("%a"))
        now = fire + timedelta(seconds=1)
    return days


def test_the_weekly_sunday_preset_runs_on_sunday():
    """The preset 'Weekly Sun 03:00' on the schedule pages."""
    assert _fire_days("0 3 * * 0", 3) == ["Sun", "Sun", "Sun"]


def test_one_to_five_is_monday_to_friday():
    assert _fire_days("0 3 * * 1-5", 6) == ["Mon", "Tue", "Wed", "Thu", "Fri", "Mon"]


def test_seven_is_sunday_too():
    assert _fire_days("0 3 * * 7", 2) == ["Sun", "Sun"]


def test_a_daily_schedule_is_unchanged():
    assert _fire_days("0 4 * * *") == ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def test_the_schedule_page_accepts_what_runs():
    assert _validate_cron("0 3 * * 7") is None
    assert _validate_cron("0 3 * * 8").startswith("Invalid cron expression")
