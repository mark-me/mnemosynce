"""The monthly check, and the email about a check that found a fault.

On the first night of every month the newest snapshot of each task that is
on the remote store is checked against it (``backup_server.check``), one
task after the other, as one run. It starts at the first whole hour from
01:00 to 05:00 at which no backup is scheduled, and waits, like a backup,
while another run holds the run slot. After it a restore of each task is tried
(``web.trials``). ``monthly_check: false`` at the top of the configuration
switches off both.

A check that finds a fault, or a monthly check that could not be done, is
told at once, by email and with a notification (``web.tell``); every check that
ended is in the next report of a run, or in the weekly summary.
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from backup_server.check import REMOTE, Check, synced
from backup_server.check_report import compose, needs_email, notice
from backup_server.config_file import task_cron
from backup_server.database import LogDB
from web import snapshot_browser as browser
from web.clock import server_zone
from web.config_file import read_config
from web.tell import tell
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


def monthly_checks(app, config: dict | None = None) -> list[Check]:
    """The checks of the monthly check: per task with snapshots, the newest
    that is on the remote store, or else the newest, which the check then
    says was not sent yet."""
    config = read_config(app) if config is None else config
    store, remote = config.get("dir_backup_local"), config.get("dir_backup_remote")
    if not isinstance(store, str) or not isinstance(remote, str):
        return []
    ssh_config = Path(app.config["SSH_CONFIG_PATH"])
    checks = []
    for task in config.get("tasks") or []:
        if not isinstance(task, dict) or not isinstance(task.get("name"), str) \
                or not isinstance(task.get("dir_source"), str):
            continue
        task_dir = Path(store) / task["name"]
        found = browser.snapshots(task_dir)
        if not found:
            continue
        sent = synced(task_dir, remote, task["name"])
        snapshot = next((s for s in found if s in sent), found[0])
        checks.append(Check(
            task=task["name"], snapshot=snapshot, against=REMOTE, task_dir=task_dir,
            dir_source=task["dir_source"], dir_remote=remote,
            ssh_config_file=ssh_config if ssh_config.is_file() else None, monthly=True,
        ))
    return checks


def run_monthly_check(app, check: bool = True) -> None:
    """Check the newest snapshot of each task against the remote store, and then try a restore of
    each, waiting for the run slot as a scheduled backup does.

    Args:
        check: False to try a restore alone, as the check began before a restart.
    """
    from web import runs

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


def tell_checks(app, statuses: list[dict]) -> bool:
    """Tell about the checks of *statuses* that need it (``needs_email``) at once.

    Returns:
        True when an email or notification was sent.
    """
    urgent = [s for s in statuses if needs_email(s)]
    if not urgent:
        return False
    config = read_config(app)
    return tell(app, config, "snapshot check",
                lambda sender, recipients: compose(urgent, sender, recipients),
                lambda: notice(urgent))
