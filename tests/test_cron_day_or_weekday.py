"""A cron expression with both a day of the month and a weekday runs on a day
that matches either, as in cron.

When one of the two fields starts with ``*`` (also ``*/2``), cron counts it as
unrestricted, and a day has to match both, as before.
"""

from datetime import UTC, datetime

import pytest

from web.missed_runs import last_fire_time
from web.routes.schedule import _validate_cron
from web.scheduler import cron_trigger


def _fires(cron: str, after: datetime, count: int) -> list[datetime]:
    trigger = cron_trigger(cron)
    fires, previous, now = [], None, after
    for _ in range(count):
        fire = trigger.get_next_fire_time(previous, now)
        fires.append(fire)
        previous = now = fire
    return fires


def _days(cron: str, count: int) -> list[str]:
    """The first fire days in 2027, as ``01-04``; 2027-01-01 is a Friday."""
    return [f.strftime("%m-%d") for f in _fires(cron, datetime(2027, 1, 1, tzinfo=UTC), count)]


def test_a_day_of_the_month_or_a_weekday():
    # Every Monday, and on the 1st
    assert _days("0 4 1 * mon", 6) == ["01-01", "01-04", "01-11", "01-18", "01-25", "02-01"]


def test_a_day_that_matches_both_runs_once():
    # 2027-02-01 is a Monday and the 1st
    fires = _fires("0 4 1 * mon", datetime(2027, 1, 30, tzinfo=UTC), 2)
    assert fires == [datetime(2027, 2, 1, 4, tzinfo=UTC), datetime(2027, 2, 8, 4, tzinfo=UTC)]


def test_friday_or_the_13th():
    assert _days("0 4 13 * fri", 5) == ["01-01", "01-08", "01-13", "01-15", "01-22"]


@pytest.mark.parametrize(
    ("cron", "days"),
    [
        ("0 4 1 * *", ["01-01", "02-01", "03-01"]),
        ("0 4 * * mon", ["01-04", "01-11", "01-18"]),
        # */2 starts with *, so both have to match: an odd day that is a Monday
        ("0 4 */2 * mon", ["01-11", "01-25", "02-01"]),
    ],
)
def test_an_unrestricted_field_leaves_the_other_alone(cron, days):
    assert _days(cron, 3) == days


def test_the_weekday_still_counts_from_sunday():
    # 0 is Sunday: every Sunday, and on the 15th
    assert _days("0 4 15 * 0", 4) == ["01-03", "01-10", "01-15", "01-17"]


def test_a_missed_run_is_found_on_either_day():
    # Down from Saturday 2 to Tuesday 5 January: the Monday run was missed
    went_down = datetime(2027, 1, 2, 12, tzinfo=UTC).timestamp()
    now = datetime(2027, 1, 5, 12, tzinfo=UTC).timestamp()
    assert last_fire_time("0 4 1 * mon", went_down, now) == datetime(
        2027, 1, 4, 4, tzinfo=UTC).timestamp()


def test_the_schedule_page_accepts_both_fields():
    assert _validate_cron("0 4 1 * mon") is None
    assert _validate_cron("0 4 1 * 8") is not None
