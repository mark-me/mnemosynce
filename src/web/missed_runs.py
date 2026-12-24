"""Backups that did not happen: runs that were interrupted, and scheduled runs
that were missed.

When the server starts, ``start_watching``:

- stores the runs that were going when it stopped as interrupted runs (see
  ``LogDB.close_interrupted_runs``);
- looks for scheduled runs that fell in the time it was down. The app writes
  the time to ``DATA_ROOT/heartbeat`` every minute while it runs, so at the
  next start the last time in that file is when it went down. A task whose
  current schedule should have started it after that time, and that did not
  start since, missed a run. Missed runs of one task count as one: the last;
- has the scheduler report a run it starts more than five minutes late (its
  ``misfire_grace_time``) as missed too;
- and a run it skips because the task's previous run is still going, or still
  waits for another task's run to finish: a task has one job, and the
  scheduler runs one instance of a job at a time.

Nothing starts on its own: a missed run is a warning on the dashboard, with a
button to run it, and a line in the next report.
"""

import logging
import os
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apscheduler.events import EVENT_JOB_MAX_INSTANCES, EVENT_JOB_MISSED

from backup_server.backup_task import task_lock_held
from backup_server.database import LogDB
from web.clock import show_unix
from web.i18n import _

logger = logging.getLogger(__name__)

HEARTBEAT_FILE = "heartbeat"
HEARTBEAT_SECONDS = 60
_HEARTBEAT_JOB = "heartbeat"
_TASK_JOB_PREFIX = "backup_task_"
# A schedule that fires every minute during a month of downtime has 43,200
# fire times; stop counting well beyond that.
_MAX_FIRE_TIMES = 1_000_000

_listener = None


def _reason(code: str) -> str:
    """Why a scheduled run did not happen, after "The backup of … did not run:"."""
    return {
        "down": _("the server was not running"),
        "late": _("the server would have started it more than five minutes late"),
        "busy": _("the previous run of the task was still going"),
        "queued": _("the previous run of the task was still waiting for another task's run to "
                    "finish"),
    }.get(code, code)


def start_watching(app, sched) -> None:
    """At startup: store interrupted runs, note the scheduled runs missed while
    the server was down, then keep the heartbeat and watch for late runs.

    A failure here is logged; it must not keep the server from starting.

    Args:
        app: The Flask application.
        sched: The scheduler.
    """
    data_root = Path(app.config["DATA_ROOT"])
    try:
        went_down = read_heartbeat(data_root)
        close_interrupted_runs(app)
        if went_down is not None:
            find_missed_runs(app, went_down, time.time())
    except Exception:
        logger.warning("Could not check for interrupted and missed runs", exc_info=True)

    write_heartbeat(data_root)
    sched.add_job(
        write_heartbeat, "interval", seconds=HEARTBEAT_SECONDS, args=[data_root],
        id=_HEARTBEAT_JOB, replace_existing=True,
    )
    global _listener
    if _listener is not None:
        sched.remove_listener(_listener)
    _listener = lambda event: on_job_not_run(app, event)  # noqa: E731
    sched.add_listener(_listener, EVENT_JOB_MISSED | EVENT_JOB_MAX_INSTANCES)


def read_heartbeat(data_root: Path) -> float | None:
    """The last time the app wrote down that it was running, or None."""
    try:
        return float((data_root / HEARTBEAT_FILE).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def write_heartbeat(data_root: Path) -> None:
    """Write down that the app is running, now. Replaces the file in one step,
    so a crash halfway leaves the previous time."""
    try:
        fd, tmp = tempfile.mkstemp(dir=data_root, prefix=".heartbeat-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"{time.time():.0f}\n")
        os.replace(tmp, data_root / HEARTBEAT_FILE)
    except OSError:
        logger.warning("Could not write %s", data_root / HEARTBEAT_FILE, exc_info=True)


def close_interrupted_runs(app) -> list[str]:
    """Store the runs that were going when the server stopped as interrupted."""
    db_path = Path(app.config["DB_PATH"])
    if not db_path.exists():
        return []
    with LogDB(db_path) as log_db:
        return log_db.close_interrupted_runs(task_lock_held)


def last_fire_time(cron: str, after: float, until: float) -> float | None:
    """The last time *cron* fires after *after* and at or before *until*.

    Args:
        cron: A five-field cron expression, as the scheduler reads it.
        after: Unix time; a fire time at this moment does not count.
        until: Unix time.

    Returns:
        The fire time as Unix time, or None when it does not fire in between.
    """
    from web.scheduler import cron_trigger

    trigger = cron_trigger(cron)
    start = datetime.fromtimestamp(after, tz=UTC) + timedelta(seconds=1)
    end = datetime.fromtimestamp(until, tz=UTC)
    last = None
    fire = trigger.get_next_fire_time(None, start)
    for _count in range(_MAX_FIRE_TIMES):
        if fire is None or fire > end:
            break
        last = fire
        fire = trigger.get_next_fire_time(fire, fire + timedelta(seconds=1))
    return last.timestamp() if last else None


def find_missed_runs(app, went_down: float, now: float) -> list[str]:
    """Note the scheduled runs that fell between *went_down* and *now* and did
    not start.

    The schedules are those in the config now: a schedule changed while the
    server was down counts as it is now.

    Args:
        app: The Flask application.
        went_down: The last heartbeat before this start (Unix time).
        now: Unix time.

    Returns:
        The tasks that missed a run.
    """
    from web.scheduler import _load_task_schedules

    missed = []
    schedules = _load_task_schedules(app)
    if not schedules:
        return missed
    with LogDB(Path(app.config["DB_PATH"])) as log_db:
        for task, cron in schedules.items():
            try:
                fire = last_fire_time(cron, went_down, now)
            except ValueError:
                logger.warning("Cannot read the schedule of task '%s': %r", task, cron)
                continue
            if fire is None:
                continue
            last = log_db.last_run_start(task)
            if last is not None and last >= fire:
                continue
            if log_db.add_missed_run(task, fire, "down"):
                missed.append(task)
    return missed


def on_job_not_run(app, event) -> None:
    """The scheduler did not start a task's run, and says so with *event*:

    - ``EVENT_JOB_MISSED``: it would have been more than five minutes late, as
      after the computer was suspended;
    - ``EVENT_JOB_MAX_INSTANCES``: the task's job was still running, because
      its previous run is still going (``busy``), or still waits for the run of
      other tasks to finish (``queued``), as only one backup runs at a time.
    """
    job_id = getattr(event, "job_id", "") or ""
    if not job_id.startswith(_TASK_JOB_PREFIX):
        return
    task = job_id[len(_TASK_JOB_PREFIX):]
    if event.code == EVENT_JOB_MAX_INSTANCES:
        reason = _busy_or_queued(task)
        times = event.scheduled_run_times
    else:
        reason, times = "late", [event.scheduled_run_time]
    try:
        with LogDB(Path(app.config["DB_PATH"])) as log_db:
            for when in times:
                log_db.add_missed_run(task, when.timestamp(), reason)
    except Exception:
        logger.warning("Could not note the missed run of task '%s'", task, exc_info=True)


def _busy_or_queued(task: str) -> str:
    """Why a task's job is still running: ``busy`` when the run going now
    includes the task, ``queued`` when it waits for that run to finish."""
    from web.run_state import state

    snapshot = state.snapshot()
    return "busy" if snapshot["active"] and task in snapshot["tasks"] else "queued"


def missed_run_warnings(db_path: Path) -> list[dict]:
    """The missed runs to warn of on the dashboard, one warning per moment.

    Tasks that share a schedule missed the same moment, and get one warning.

    Returns:
        Per warning ``when`` (display string), ``reason`` (text), ``tasks``
        and ``ids`` (the notices, for dismissing them), oldest first.
    """
    if not db_path.exists():
        return []
    with LogDB(db_path) as log_db:
        runs = log_db.missed_runs()
    warnings: dict[tuple, dict] = {}
    for run in runs:
        key = (run["dt"], run["reason"])
        warning = warnings.setdefault(key, {
            "when": show_unix(run["dt"]),
            "reason": _reason(run["reason"]),
            "tasks": [],
            "ids": [],
        })
        warning["tasks"].append(run["task"])
        warning["ids"].append(run["id"])
    return list(warnings.values())
