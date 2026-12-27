"""The monthly check: when it runs, and what it does.

On the first night of every month the newest snapshot of each task that is
on the remote store is checked against it (``backup_server.check``), one
task after the other, as one run. It starts at the first whole hour from
01:00 to 05:00 at which no backup is scheduled, and waits, like a backup,
while another run holds the run slot. After it a restore of each task is tried
(``web.trials``). ``monthly_check: false`` at the top of the configuration
switches off both.

Which checks they are, and what is told of them, is in ``web.checks``.
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from backup_server.config_file import task_cron
from backup_server.database import LogDB
from web import runs
from web.checks import monthly_checks
from web.clock import server_zone
from web.config_file import read_config
from web.trials import trials

logger = logging.getLogger(__name__)

_PLAN_JOB = "monthly_check_plan"
_RUN_JOB = "monthly_check"
# The hours of the first night the check may start at, in this order
NIGHT_HOURS = (1, 2, 3, 4, 5)


def start_monthly_check(app, sched, now: datetime | None = None) -> None:
    """Plan the check each month, just after midnight on the 1st, and plan this
    month's now when a restart in the first night lost it (``catch_up``)."""
    sched.add_job(plan_monthly_check, "cron", day=1, hour=0, minute=5, args=[app, sched],
                  id=_PLAN_JOB, replace_existing=True)
    catch_up(app, sched, now)


def catch_up(app, sched, now: datetime | None = None) -> datetime | None:
    """Plan this month's check again after a restart in the first night.

    The planned check lives in the scheduler's memory only, so a restart
    between 00:05 on the 1st and the check loses it. Up to the end of the
    last hour the check may start at (``NIGHT_HOURS``), it is planned again,
    unless the trial of a restore, which comes after the check, started this
    night already.

    Returns:
        When it runs, or None when nothing was planned.
    """
    now = now or datetime.now(server_zone())
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.day != 1 or now < midnight + timedelta(minutes=5) \
            or now.hour > max(NIGHT_HOURS):
        return None
    try:
        checked, tried = _began(app, midnight)
    except Exception:
        logger.warning("Cannot read whether the monthly check ran", exc_info=True)
        return None
    if tried:
        return None
    logger.info("A restart lost this night's monthly %s: it is planned again",
                "trial of a restore" if checked else "check")
    return plan_monthly_check(app, sched, now, check=not checked)


def enabled(config: dict) -> bool:
    """Whether the monthly check runs: ``monthly_check``, true by default."""
    return config.get("monthly_check", True) is not False


def plan_monthly_check(app, sched, now: datetime | None = None,
                       check: bool = True) -> datetime | None:
    """Add this night's check at the first free hour (``free_hour``).

    Args:
        check: False for the trial of a restore alone.

    Returns:
        When it runs, or None when the monthly check is switched off.
    """
    config = read_config(app)
    if not enabled(config):
        logger.info("The monthly check is switched off (monthly_check: false)")
        return None
    now = now or datetime.now(server_zone())
    hour = free_hour(_crons(config), now.replace(hour=0, minute=0, second=0, microsecond=0))
    # After a restart in the night (catch_up) the free hour may have gone by
    at = max(now.replace(hour=hour, minute=0, second=0, microsecond=0),
             now + timedelta(minutes=1))
    sched.add_job(run_monthly_check, "date", run_date=at, args=[app, check], id=_RUN_JOB,
                  replace_existing=True, misfire_grace_time=6 * 3600)
    logger.info("The monthly check runs at %s", at.strftime("%Y-%m-%d %H:%M %Z"))
    return at


def free_hour(crons: list[str], midnight: datetime) -> int:
    """The first hour of ``NIGHT_HOURS`` in which none of *crons* fires on
    the day that starts at *midnight*; the first of them when every hour has
    a backup, as the check then waits for it anyway."""
    from web.scheduler import cron_trigger

    busy: set[int] = set()
    end = midnight + timedelta(hours=max(NIGHT_HOURS) + 1)
    for cron in crons:
        try:
            trigger = cron_trigger(cron)
        except ValueError:
            continue
        fire = trigger.get_next_fire_time(None, midnight)
        while fire is not None and fire < end:
            busy.add(fire.hour)
            fire = trigger.get_next_fire_time(fire, fire + timedelta(minutes=1))
    return next((h for h in NIGHT_HOURS if h not in busy), NIGHT_HOURS[0])


def _crons(config: dict) -> list[str]:
    """The cron expressions of the schedules that are switched on."""
    found = []
    for task in config.get("tasks") or []:
        if isinstance(task, dict) and (cron := task_cron(task, config.get("schedule"))):
            found.append(cron)
    return found


def run_monthly_check(app, check: bool = True) -> None:
    """Check the newest snapshot of each task against the remote store, and then try a restore of
    each, waiting for the run slot as a scheduled backup does.

    Args:
        check: False to try a restore alone, as the check began before a restart.
    """
    config = read_config(app)
    if not enabled(config):
        return
    if check and (checks := monthly_checks(app, config)):
        logger.info("The monthly check starts: %d task(s)", len(checks))
        label = (f"Monthly check of {len(checks)} task{'' if len(checks) == 1 else 's'} against "
                 "the remote store")
        if not runs.run_checks(app, checks, reserved=False, label=label):
            logger.info("The monthly check was stopped, so no restore is tried")
            return
    if found := trials(app, config, monthly=True):
        logger.info("The monthly trial of a restore starts")
        runs.run_trials(app, found, reserved=False, label="Monthly trial of a restore")


def _began(app, midnight: datetime) -> tuple[bool, bool]:
    """Whether the monthly check, and the monthly trial of a restore, began since *midnight*."""
    db = Path(app.config["DB_PATH"])
    if not db.exists():
        return False, False
    since = midnight.timestamp()
    with LogDB(str(db)) as log_db:
        return log_db.monthly_check_since(since), log_db.trials.monthly_since(since)
