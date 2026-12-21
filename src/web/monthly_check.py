"""The monthly check, and the email about a check that found a fault.

On the first night of every month the newest snapshot of each task that is
on the remote store is checked against it (``backup_server.check``), one
task after the other, as one run. It starts at the first whole hour from
01:00 to 05:00 at which no backup is scheduled, and waits, like a backup,
while another run holds the run slot. ``monthly_check: false`` at the top of
the configuration switches it off.

A check that finds a fault, or a monthly check that could not be done, is
emailed at once to ``email_report`` and ``email_admin``; every check that
ended is in the next report of a run, or in the weekly summary.
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from backup_server.check import REMOTE, Check, synced
from backup_server.check_report import compose, needs_email
from backup_server.email_report import send_message
from backup_server.mail_server import MailSettingsError
from web import snapshot_browser as browser
from web.clock import server_zone
from web.mail import configured_server, read_config

logger = logging.getLogger(__name__)

_PLAN_JOB = "monthly_check_plan"
_RUN_JOB = "monthly_check"
# The hours of the first night the check may start at, in this order
NIGHT_HOURS = (1, 2, 3, 4, 5)


def start_monthly_check(app, sched) -> None:
    """Plan the check each month, just after midnight on the 1st."""
    sched.add_job(plan_monthly_check, "cron", day=1, hour=0, minute=5, args=[app, sched],
                  id=_PLAN_JOB, replace_existing=True)


def enabled(config: dict) -> bool:
    """Whether the monthly check runs: ``monthly_check``, true by default."""
    return config.get("monthly_check", True) is not False


def plan_monthly_check(app, sched, now: datetime | None = None) -> datetime | None:
    """Add this night's check at the first free hour (``free_hour``).

    Returns:
        When it runs, or None when the monthly check is switched off.
    """
    config = read_config(app)
    if not enabled(config):
        logger.info("The monthly check is switched off (monthly_check: false)")
        return None
    now = now or datetime.now(server_zone())
    hour = free_hour(_crons(config), now.replace(hour=0, minute=0, second=0, microsecond=0))
    at = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    sched.add_job(run_monthly_check, "date", run_date=at, args=[app], id=_RUN_JOB,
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
    def cron(schedule) -> str | None:
        if isinstance(schedule, dict) and schedule.get("enabled", True) \
                and isinstance(schedule.get("cron"), str):
            return schedule["cron"]
        return None

    found = []
    default = cron(config.get("schedule"))
    for task in config.get("tasks") or []:
        if isinstance(task, dict):
            own = cron(task["schedule"]) if "schedule" in task else default
            if own:
                found.append(own)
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


def run_monthly_check(app) -> None:
    """Check the newest snapshot of each task against the remote store,
    waiting for the run slot as a scheduled backup does."""
    from web import scheduler

    config = read_config(app)
    if not enabled(config):
        return
    checks = monthly_checks(app, config)
    if not checks:
        logger.info("The monthly check found no snapshots to check")
        return
    logger.info("The monthly check starts: %d task(s)", len(checks))
    scheduler.run_checks(app, checks, reserved=False,
                         label=f"Monthly check of {len(checks)} task"
                               f"{'' if len(checks) == 1 else 's'} against the remote store")


def email_checks(app, statuses: list[dict]) -> bool:
    """Email the checks of *statuses* that need it (``needs_email``) at once.

    Returns:
        True when an email was sent.
    """
    urgent = [s for s in statuses if needs_email(s)]
    if not urgent:
        return False
    config = read_config(app)
    sender, report = config.get("email_sender"), config.get("email_report")
    if not sender or not report:
        logger.error("Cannot email the check: email_sender or email_report is not set")
        return False
    try:
        server = configured_server(app, str(sender))
    except MailSettingsError as exc:
        logger.error("Could not email the check: %s", exc)
        return False
    recipients = [str(report)]
    admin = config.get("email_admin")
    if admin and admin != report:
        recipients.append(str(admin))
    message = compose(urgent, str(sender), recipients)
    return send_message(server.send, str(sender), recipients, message.as_string(),
                        "snapshot check")
