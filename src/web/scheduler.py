"""APScheduler singleton for the backup runner.

Plans when each task runs; ``web.runs`` runs it.

Free of Flask imports so it can be imported without an application context.
The Flask app factory calls init_scheduler(app) once at startup.
The schedules are in backup_config.yml: the global one and each task's own.
"""

import logging
import threading
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger

from backup_server.config_file import task_cron
from web import runs, settings_copy, settings_form
from web.clock import server_zone, show
from web.config_file import read_config, read_file, tasks_of
from web.config_history import write_config
from web.config_text import set_settings
from web.i18n import _
from web.mail import mail_settings, notify_settings

logger = logging.getLogger(__name__)

#: The job of a task is named after it, with this in front
TASK_JOB_PREFIX = "backup_task_"

_scheduler: BackgroundScheduler | None = None
_lock = threading.Lock()

# Serialises read-modify-write of backup_config.yml by the schedule functions
# and the job re-registration that follows, so concurrent saves do not drop
# each other's changes.
_config_lock = threading.RLock()


def get_scheduler() -> BackgroundScheduler:
    """Return the shared APScheduler instance used for scheduled backups.

    This lazily creates and starts a singleton BackgroundScheduler in the
    server's time zone, so all scheduled jobs in the app share the same scheduler.

    Returns:
        The global BackgroundScheduler instance, creating it if necessary.
    """
    global _scheduler
    if _scheduler is None:
        with _lock:
            if _scheduler is None:
                _scheduler = BackgroundScheduler(timezone=server_zone())
                _scheduler.start()
                logger.info("APScheduler started")
    return _scheduler


def init_scheduler(app) -> None:
    """Initialize per-task scheduled jobs from backup_config.yml.

    Reads the config, computes each task's effective schedule (task-level
    overrides the global default), and registers one APScheduler job per
    task that has an enabled schedule. First it stores the runs a restart
    interrupted and notes the scheduled runs missed while the server was down
    (see ``web.missed_runs``).

    Args:
        app: The Flask application used to load configuration and persist schedule state.
    """
    sched = get_scheduler()
    from web.missed_runs import start_watching
    from web.monthly_check import start_monthly_check
    from web.stale import start_stale_check
    from web.store import start_store_check
    from web.weekly_summary import start_summary

    # Before the jobs are registered: what happened while the server was down
    runs.close_open_restores(app)
    runs.close_open_jobs(app)
    start_watching(app, sched)
    start_summary(app, sched)
    start_stale_check(app, sched)
    start_store_check(app, sched)
    start_monthly_check(app, sched)
    task_schedules = load_task_schedules(app)
    for task_name, cron in task_schedules.items():
        _register_task_job(app, sched, task_name, cron)
        logger.info("Restored scheduled job for task '%s': %s", task_name, cron)
    # A configuration that cannot be read has no schedules, so no run would tell
    sched.add_job(tell_config_problem, args=[app], id="config_problem", replace_existing=True,
                  misfire_grace_time=None)


def tell_config_problem(app) -> None:
    """Tell when the configuration cannot be used (``backup_server.config_problem``), once the
    setup was finished."""
    from backup_server.config_problem import read_and_tell
    from web.setup_state import was_finished

    if not _config_path(app).exists() or not was_finished(app):
        return
    try:
        read_and_tell(str(_config_path(app)), {**mail_settings(app), **notify_settings(app)},
                      Path(app.config["DB_PATH"]).parent)
    except Exception:
        logger.debug("The configuration cannot be used", exc_info=True)  # told and logged


def _config_path(app) -> Path:
    """Return the path to backup_config.yml."""
    return Path(app.config["CONFIG_PATH"])


def load_task_schedules(app) -> dict[str, str]:
    """Read backup_config.yml and return {task_name: cron} for enabled tasks.

    A task runs at its own schedule when it has one, otherwise at the global
    schedule, each only when it has ``enabled: true``
    (``backup_server.config_file.task_cron``). Tasks with no schedule that is
    switched on are omitted.

    Args:
        app: The Flask application instance.

    Returns:
        Ordered dict of task_name → cron expression for all scheduled tasks.
    """
    file = read_file(app)
    if file.error:
        logger.warning("Could not read config for schedules: %s", file.error)

    result = {}
    for task in tasks_of(file.settings):
        if not task.get("name"):
            continue
        if cron := task_cron(task, file.settings.get("schedule")):
            result[task["name"]] = cron
    return result


class TaskConfigError(Exception):
    """The task list in backup_config.yml cannot be read or is not valid."""


def load_task_names(app) -> list[str]:
    """Return the names of the tasks in backup_config.yml, in config order.

    A missing config has no tasks. A config that cannot be read or parsed, or
    whose task list is malformed or repeats a name, raises instead, so callers
    can report a broken config rather than treat every task as missing.

    Args:
        app: The Flask application instance.

    Returns:
        The task names.

    Raises:
        TaskConfigError: When the config or its task list is not valid.
    """
    config, file = _config_path(app), read_file(app)
    if file.error:
        raise TaskConfigError(file.problem) from file.error
    tasks = file.settings.get("tasks") or []
    if not isinstance(tasks, list):
        raise TaskConfigError(_("'tasks' in %(file)s is not a list", file=config.name))
    names = []
    for task in tasks:
        name = task.get("name") if isinstance(task, dict) else None
        if not isinstance(name, str) or not name:
            raise TaskConfigError(_("A task in %(file)s has no name", file=config.name))
        if name in names:
            raise TaskConfigError(_("Task name '%(task)s' is used more than once in %(file)s",
                                    task=name, file=config.name))
        names.append(name)
    return names


def load_schedule(app) -> dict | None:
    """Load the global schedule section from backup_config.yml.

    Returns a dict with ``cron`` and ``enabled`` keys, or None when absent.

    Args:
        app: The Flask application instance.
    """
    file = read_file(app)
    if file.error:
        logger.warning("Could not read schedule from config: %s", file.error)
    sched = file.settings.get("schedule")
    if isinstance(sched, dict) and sched.get("cron"):
        return {"enabled": False, **sched}
    return None


def schedule_of(task: dict, global_schedule) -> tuple[str, str | None]:
    """Which schedule *task* follows, for the pages that show it: ``own`` or ``global`` with its
    cron expression, or ``none`` when the task runs only by hand (``task_cron``)."""
    cron = task_cron(task, global_schedule)
    if not cron:
        return "none", None
    return ("own" if task.get("schedule") else "global"), cron


# The settings before the global schedule in the file, for a schedule that is new there
_ORDER = (*settings_form.FIELDS, "schedule")


def _change_schedule(app, entry: dict | None) -> None:
    """Write the global schedule into backup_config.yml, or take it out with None, leave the
    rest of the file as it was, and register the jobs again.

    Raises:
        yaml.YAMLError, ValueError, OSError: It could not be written; the file stays as it was
            (``web.config_text.set_settings()``).
    """
    with _config_lock:
        file = read_file(app)
        if not file.readable:
            raise file.error
        written = set_settings(file.text, {"schedule": entry}, _ORDER)
        if written != file.text:
            write_config(_config_path(app), written, "schedule")
            settings_copy.after_change(app)
        refresh_jobs(app)


def save_schedule(app, cfg: dict) -> None:
    """Write the global schedule: *cfg* has ``cron`` (str) and ``enabled`` (bool). A task's own
    schedule is set in the task form. For what it raises, see ``_change_schedule``."""
    _change_schedule(app, {"cron": cfg["cron"], "enabled": bool(cfg.get("enabled", False))})


def remove_schedule(app) -> None:
    """Take the global schedule out, so only the tasks with an enabled schedule of their own
    keep a job. For what it raises, see ``_change_schedule``."""
    _change_schedule(app, None)


def refresh_jobs(app) -> None:
    """Register the backup jobs again from backup_config.yml, after any change
    to it: a task added, renamed or deleted, or a schedule changed, in the
    editor, the task form or the Schedule page. A task with no enabled
    schedule has no job; one whose cron expression cannot be used is logged
    and skipped, so the others still run."""
    with _config_lock:
        sched = get_scheduler()
        for job in sched.get_jobs():
            if job.id.startswith(TASK_JOB_PREFIX):
                sched.remove_job(job.id)
        for task_name, cron in load_task_schedules(app).items():
            try:
                _register_task_job(app, sched, task_name, cron)
            except ValueError as exc:
                logger.error("Cannot schedule task '%s' with '%s': %s", task_name, cron, exc)


def _register_task_job(app, sched: BackgroundScheduler, task_name: str, cron: str) -> None:
    """Register or replace a per-task scheduled backup job.

    Args:
        app: The Flask application instance.
        sched: The BackgroundScheduler instance.
        task_name: The name of the task to schedule.
        cron: A five-field cron expression, in the server's time zone.

    Raises:
        ValueError: If the cron expression does not contain exactly five fields.
    """
    job_id = f"{TASK_JOB_PREFIX}{task_name}"
    if sched.get_job(job_id):
        sched.remove_job(job_id)
    sched.add_job(
        runs.run_backup,
        trigger=cron_trigger(cron),
        id=job_id,
        args=[app, task_name],
        replace_existing=True,
        misfire_grace_time=300,
    )


def cron_trigger(cron: str) -> BaseTrigger:
    """The trigger of a five-field cron expression, in the server's time zone.

    The weekday field means what it means in cron (see ``cron_weekdays``). When
    both the day of the month and the weekday are restricted (neither starts
    with ``*``), a day matches when either of them matches, as in cron:
    ``0 4 1 * mon`` runs on every Monday and on the 1st. APScheduler wants both
    to match, so such an expression becomes two triggers, one per field, and
    fires at the earlier of the two.

    Raises:
        ValueError: If the cron expression does not contain exactly five fields,
            or a field is not valid.
    """
    parts = cron.strip().split()
    if len(parts) != 5:
        raise ValueError(_("Cron must have 5 fields, got: %(text)s", text=repr(cron)))
    minute, hour, day, month, day_of_week = parts
    weekdays = cron_weekdays(day_of_week)

    def trigger(day: str, day_of_week: str) -> CronTrigger:
        return CronTrigger(
            minute=minute, hour=hour, day=day, month=month,
            day_of_week=day_of_week, timezone=server_zone(),
        )

    if day.startswith("*") or day_of_week.startswith("*"):
        return trigger(day, weekdays)
    return OrTrigger([trigger(day, "*"), trigger("*", weekdays)])


_WEEKDAY_NAMES = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")


def cron_weekdays(field: str) -> str:
    """The weekday field of a cron expression, as APScheduler reads it.

    Cron counts weekdays from Sunday: ``0`` and ``7`` are Sunday, ``1`` Monday.
    APScheduler counts from Monday, ``0`` being Monday, so a number passed on
    as it is lands a day later; a step (``*/2``) or a range through the end of
    the week (``5-7``) counts differently too. The field is worked out to the
    days it means, in cron, and given as day names, which both read the same.

    Args:
        field: A cron weekday field: ``*``, numbers 0–7 and names (``sun``),
            in lists, ranges and steps, such as ``1-5``, ``mon,wed`` or ``*/2``.

    Returns:
        ``*``, or the days as a list of names, such as ``mon,tue,wed,thu,fri``.

    Raises:
        ValueError: If the field is not a valid cron weekday field.
    """
    if field == "*":
        return field
    days: set[int] = set()
    for item in field.lower().split(","):
        span, _slash, step_text = item.partition("/")
        step = _weekday_number(step_text, allow_step=True) if step_text else 1
        if span == "*":
            first, last = 0, 6
        elif "-" in span:
            first_text, _dash, last_text = span.partition("-")
            first, last = _weekday_number(first_text), _weekday_number(last_text)
            if last == 0 and first > 0:  # 7 or sun as the end of a range: 5-7, fri-sun
                last = 7
            if first > last:
                raise ValueError(_("Weekday range runs backwards: %(text)s", text=repr(item)))
        else:
            first = _weekday_number(span)
            last = 6 if step_text else first  # 1/2: from Monday, every other day
        days.update(day % 7 for day in range(first, last + 1, step))
    if len(days) == 7:
        return "*"
    return ",".join(_WEEKDAY_NAMES[day] for day in sorted(days))


def _weekday_number(text: str, allow_step: bool = False) -> int:
    """A cron weekday (0–7 or a name) as 0–6 from Sunday; a step as itself."""
    if text.isdigit():
        number = int(text)
        if allow_step:
            if number < 1:
                raise ValueError(
                    _("A weekday step must be at least 1, got %(text)s", text=repr(text)))
            return number
        if number > 7:
            raise ValueError(
                _("A weekday is 0–7 (0 and 7 are Sunday), got %(text)s", text=repr(text)))
        return number % 7
    if not allow_step and text in _WEEKDAY_NAMES:
        return _WEEKDAY_NAMES.index(text)
    raise ValueError(_("Not a weekday: %(text)s", text=repr(text)))


def get_job_status(app) -> dict:
    """The schedule of every task and its next run.

    Returns:
        A dict with ``global_schedule``, ``tasks`` and ``running`` (true while any backup is
        running). ``tasks`` has every task in the order of the configuration: its ``name``, which
        schedule it follows and the cron expression (``schedule_of``) as ``follows`` and
        ``cron``, and its next run.
    """
    sched = get_scheduler()
    settings = read_config(app)
    tasks = []
    for task in tasks_of(settings):
        if not task.get("name"):
            continue
        follows, cron = schedule_of(task, settings.get("schedule"))
        job = sched.get_job(f"{TASK_JOB_PREFIX}{task['name']}")
        next_run = job.next_run_time if job else None
        tasks.append({
            "name": task["name"],
            "follows": follows,
            "cron": cron,
            "next_run_iso": next_run.isoformat() if next_run else None,
            "next_run_display": show(next_run) if next_run else "—",
        })
    return {
        "global_schedule": load_schedule(app),
        "tasks": tasks,
        "running": runs.is_run_active(),
    }
