"""The warning when backups stopped.

A task is late when its last successful run (backup, retention and sync)
ended longer ago than its limit: ``stale_after_days`` in the task, or by
default a little more than the longest time between two runs of its schedule
(a daily schedule: two days; a weekly one: eight). A schedule that is switched
off (``enabled: false``) keeps its limit, so a schedule switched off by
mistake warns; a task without any schedule has no limit unless it sets one.

The dashboard asks ``late_tasks`` when it is shown. A job checks every hour
(``check_stale``) and emails ``email_report`` and ``email_admin`` when a task
goes late, again every three days while it stays late, and once when it is
back, also when no run happens at all to send a report.
"""

import logging
import math
import time
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from backup_server.database import LogDB
from backup_server.email_report import send_message
from backup_server.mail_server import MailSettingsError
from backup_server.stale_warning import compose
from web.clock import server_zone
from web.mail import configured_server, read_config

logger = logging.getLogger(__name__)

_JOB = "stale_check"
CHECK_MINUTES = 60
REPEAT_SECONDS = 3 * 86400
_DAY = 86400.0
# How far ahead the schedule's fire times are looked at for the longest gap,
# and at most how many: enough for a weekly pattern of a schedule that fires
# every minute.
_GAP_WINDOW = timedelta(days=400)
_GAP_FIRE_TIMES = 20_000


def start_stale_check(app, sched) -> None:
    """Check every hour whether a task went late, or is back."""
    sched.add_job(
        check_stale, "interval", minutes=CHECK_MINUTES, args=[app],
        id=_JOB, replace_existing=True,
    )


@lru_cache(maxsize=64)
def default_limit_days(cron: str) -> int:
    """The default limit of a schedule, in days: the longest time between two
    of its runs, rounded up to whole days, plus one day.

    An hour of slack is taken off first, so a daily schedule across a change to
    or from summer time (a gap of 25 hours) still counts as one day. Every
    limit is at least two days.
    """
    from web.scheduler import cron_trigger

    trigger = cron_trigger(cron)
    now = datetime.now(server_zone())
    end = now + _GAP_WINDOW
    previous = trigger.get_next_fire_time(None, now)
    longest = 0.0
    for _ in range(_GAP_FIRE_TIMES):
        if previous is None or previous > end:
            break
        fire = trigger.get_next_fire_time(previous, previous + timedelta(seconds=1))
        if fire is None:
            break
        longest = max(longest, (fire - previous).total_seconds())
        previous = fire
    return max(1, math.ceil((longest - 3600) / _DAY)) + 1


def limits(config: dict) -> dict[str, int]:
    """Per task with a limit, its limit in days."""
    global_cron = _cron(config.get("schedule"))
    result = {}
    for task in config.get("tasks") or []:
        if not isinstance(task, dict) or "name" not in task:
            continue
        days = task.get("stale_after_days")
        if isinstance(days, int) and not isinstance(days, bool) and days >= 1:
            result[task["name"]] = days
            continue
        cron = _cron(task["schedule"]) if "schedule" in task else global_cron
        if cron:
            try:
                result[task["name"]] = default_limit_days(cron)
            except ValueError:
                logger.warning("Cannot read the schedule of task '%s': %r", task["name"], cron)
    return result


def _cron(schedule) -> str | None:
    """The cron expression of a schedule section, switched on or off."""
    if isinstance(schedule, dict) and isinstance(schedule.get("cron"), str):
        return schedule["cron"].strip() or None
    return None


def late_tasks(app, now: float | None = None) -> dict[str, dict]:
    """The tasks that are late now.

    Returns:
        Per late task ``days`` (whole days since its last successful run, or
        since Mnemosynce watches it when it never had one), ``limit`` and
        ``text``: *No backup for 3 days*, or *No copy on the remote store for
        3 days* when the backup itself succeeded since.
    """
    now = time.time() if now is None else now
    task_limits = limits(read_config(app))
    db_path = Path(app.config["DB_PATH"])
    if not task_limits or not db_path.exists():
        return {}
    with LogDB(str(db_path)) as db:
        return _late(db, task_limits, now)[0]


def _late(db: LogDB, task_limits: dict[str, int], now: float) -> tuple[dict, dict]:
    """The late tasks, as ``late_tasks``, and the state of every task, with
    ``first_seen`` filled in for a task that is new to the warning."""
    successes = db.last_success_ends()
    first_runs = db.first_run_starts()
    states = db.stale_states()
    late = {}
    for task, limit in task_limits.items():
        state = states.setdefault(task, {"first_seen": None, "dt_late": None, "dt_emailed": None})
        if state["first_seen"] is None:
            state["first_seen"] = now
            state["new"] = True
        whole, backup = successes.get(task, (None, None))
        since = whole if whole is not None else min(
            state["first_seen"], first_runs.get(task, state["first_seen"]))
        if now - since <= limit * _DAY:
            continue
        days = int((now - since) // _DAY)
        unit = "day" if days == 1 else "days"
        if backup is not None and backup > since:
            text = f"No copy on the remote store for {days} {unit}"
        else:
            text = f"No backup for {days} {unit}"
        late[task] = {"days": days, "limit": limit, "text": text}
    return late, states


def check_stale(app, now: float | None = None) -> bool:
    """Email about the tasks that went late, stay late, or are back.

    A task that goes over its limit is in the next email; while it stays over,
    again every three days; when it has a successful run again, once more. One
    email holds all of them. When it cannot be sent, nothing is marked as
    emailed, so the next check tries again.

    Args:
        app: The Flask application.
        now: The time to check at (Unix time); the current time by default.

    Returns:
        bool: True when an email was sent.
    """
    now = time.time() if now is None else now
    config = read_config(app)
    task_limits = limits(config)
    db_path = Path(app.config["DB_PATH"])
    with LogDB(str(db_path)) as db:
        late, states = _late(db, task_limits, now)
        went_late, still_late, back = [], [], []
        for task in task_limits:
            state = states[task]
            if task in late:
                if state["dt_late"] is None:
                    went_late.append(task)
                elif state["dt_emailed"] is None or now - state["dt_emailed"] >= REPEAT_SECONDS:
                    still_late.append(task)
            elif state["dt_late"] is not None:
                back.append(task)
        for task in task_limits:
            if states[task].pop("new", False):
                db.set_stale_state(task, states[task]["first_seen"], None, None)
        if not (went_late or still_late or back):
            return False
        if not _email(app, config, late, went_late + still_late, back):
            return False
        for task in went_late:
            db.set_stale_state(task, states[task]["first_seen"], now, now)
        for task in still_late:
            db.set_stale_state(task, states[task]["first_seen"], states[task]["dt_late"], now)
        for task in back:
            db.set_stale_state(task, states[task]["first_seen"], None, None)
    return True


def _email(app, config: dict, late: dict, late_names: list[str], back: list[str]) -> bool:
    """Send one email about *late_names* and *back*; True when it was sent."""
    sender, report = config.get("email_sender"), config.get("email_report")
    if not sender or not report:
        logger.error("Cannot email that backups stopped: email_sender or email_report is not set")
        return False
    try:
        server = configured_server(app, str(sender))
    except MailSettingsError as exc:
        logger.error("Could not email that backups stopped: %s", exc)
        return False
    recipients = [str(report)]
    admin = config.get("email_admin")
    if admin and admin != report:
        recipients.append(str(admin))
    lines = [{"task": task, **late[task]} for task in late_names]
    message = compose(lines, back, str(sender), recipients)
    return send_message(server.send, str(sender), recipients, message.as_string(),
                        "late backups")

