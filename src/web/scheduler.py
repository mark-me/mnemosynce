"""APScheduler singleton for the backup runner.

Free of Flask imports so it can be imported without an application context.
The Flask app factory calls init_scheduler(app) once at startup.
The schedules are in backup_config.yml: the global one and each task's own.

This module also drives run_state updates so the progress view has live data.
"""

import logging
import logging as _logging
import shutil
import tempfile
import threading
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger

from backup_server.stop import StopSignal
from web.clock import server_zone, show
from web.config_history import write_config
from web.dashboard_data import get_step_estimates
from web.i18n import _
from web.mail import mail_settings, notify_settings
from web.run_state import CHECK_STEPS, RESTORE_STEPS, STEP_NAMES, state

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None
_job_id = "backup_run"
_lock = threading.Lock()

# Held for the whole of a backup run, whoever started it (scheduler or the
# "Run now" button): backups share run_state and the task data, so only one may
# run at a time. Gunicorn runs one worker process, so a process lock is enough.
_run_lock = threading.Lock()

# Serialises read-modify-write of backup_config.yml by the schedule functions
# and the job re-registration that follows, so concurrent saves do not drop
# each other's changes.
_config_lock = threading.RLock()


def try_reserve_run() -> bool:
    """Reserve the backup run slot without waiting.

    On success the caller owns the slot and must hand it to
    ``_run_backup(..., reserved=True)``, or give it back with ``release_run``.

    Returns:
        True when the slot was free and is now reserved, False when a backup is
        already running.
    """
    return _run_lock.acquire(blocking=False)


def release_run() -> None:
    """Give back a slot reserved with ``try_reserve_run`` that will not be used."""
    _run_lock.release()


def is_run_active() -> bool:
    """Return True while a backup run, scheduled or manual, holds the run slot."""
    return _run_lock.locked()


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
    close_open_restores(app)
    close_open_checks(app)
    start_watching(app, sched)
    start_summary(app, sched)
    start_stale_check(app, sched)
    start_store_check(app, sched)
    start_monthly_check(app, sched)
    task_schedules = _load_task_schedules(app)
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


def _load_task_schedules(app) -> dict[str, str]:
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
    import yaml as _yaml

    config = _config_path(app)
    if not config.exists():
        return {}
    try:
        raw = _yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        logger.warning("Could not read config for schedules: %s", exc)
        return {}

    from backup_server.config_file import task_cron

    result = {}
    for task in raw.get("tasks") or []:
        if not isinstance(task, dict) or not task.get("name"):
            continue
        if cron := task_cron(task, raw.get("schedule")):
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
    import yaml as _yaml

    config = _config_path(app)
    if not config.exists():
        return []
    try:
        raw = _yaml.safe_load(config.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, _yaml.YAMLError) as exc:
        raise TaskConfigError(
            _("Could not read %(file)s: %(error)s", file=config.name, error=exc)) from exc
    if raw is None:
        return []
    if not isinstance(raw, dict):
        raise TaskConfigError(
            _("%(file)s is not made of settings, each written as name: value", file=config.name))
    tasks = raw.get("tasks") or []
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
    import yaml as _yaml

    config = _config_path(app)
    if not config.exists():
        return None
    try:
        raw = _yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        sched = raw.get("schedule")
        if isinstance(sched, dict) and sched.get("cron"):
            sched.setdefault("enabled", False)
            return sched
        return None
    except Exception as exc:
        logger.warning("Could not read schedule from config: %s", exc)
        return None


def load_task_schedule(app, task_name: str) -> dict | None:
    """Return the schedule dict for a specific task, or None if not set.

    Args:
        app: The Flask application instance.
        task_name: The task name to look up.
    """
    import yaml as _yaml

    config = _config_path(app)
    if not config.exists():
        return None
    try:
        raw = _yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        for task in raw.get("tasks", []):
            if task.get("name") == task_name:
                return task.get("schedule")
        return None
    except Exception:
        return None


def save_schedule(app, cfg: dict, task_name: str | None = None) -> None:
    """Write a schedule into backup_config.yml and re-register jobs.

    When *task_name* is given the schedule is written under that task.
    Otherwise it updates the top-level global schedule.

    Args:
        app: The Flask application instance.
        cfg: Dict with ``cron`` (str) and ``enabled`` (bool) keys.
        task_name: If set, save as a per-task schedule override.
    """
    import yaml as _yaml

    with _config_lock:
        config = _config_path(app)
        try:
            raw = _yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        except Exception:
            raw = {}

        entry = {"cron": cfg["cron"], "enabled": bool(cfg.get("enabled", False))}

        if task_name:
            for task in raw.get("tasks", []):
                if task.get("name") == task_name:
                    task["schedule"] = entry
                    break
        else:
            raw["schedule"] = entry

        write_config(config, _yaml.dump(raw, default_flow_style=False, allow_unicode=True),
                     "schedule")
        refresh_jobs(app)


def refresh_jobs(app) -> None:
    """Register the backup jobs again from backup_config.yml, after any change
    to it: a task added, renamed or deleted, or a schedule changed, in the
    editor, the task form or the Schedule page. A task with no enabled
    schedule has no job; one whose cron expression cannot be used is logged
    and skipped, so the others still run."""
    with _config_lock:
        sched = get_scheduler()
        for job in sched.get_jobs():
            if job.id.startswith("backup_task_"):
                sched.remove_job(job.id)
        for task_name, cron in _load_task_schedules(app).items():
            try:
                _register_task_job(app, sched, task_name, cron)
            except ValueError as exc:
                logger.error("Cannot schedule task '%s' with '%s': %s", task_name, cron, exc)


def load_email_settings(app) -> dict:
    """When reports are emailed, from backup_config.yml, with the defaults
    filled in: ``when``, ``day`` and ``time`` (``HH:MM``)."""
    from backup_server.config_file import (
        DEFAULT_EMAIL_WHEN,
        DEFAULT_SUMMARY_DAY,
        DEFAULT_SUMMARY_TIME,
        summary_time,
    )
    from web.mail import read_config

    raw = read_config(app)
    at = summary_time(raw.get("email_summary_time", DEFAULT_SUMMARY_TIME))
    return {
        "when": raw.get("email_when", DEFAULT_EMAIL_WHEN),
        "day": str(raw.get("email_summary_day", DEFAULT_SUMMARY_DAY)).lower(),
        "time": f"{at[0]:02d}:{at[1]:02d}" if at else DEFAULT_SUMMARY_TIME,
    }


def save_email_settings(app, when: str, day: str, at: str) -> list[str]:
    """Write when reports are emailed into backup_config.yml.

    Args:
        when: ``every_run``, ``failures`` or ``weekly``.
        day: The day of the weekly summary, such as ``monday``.
        at: Its time, ``HH:MM``.

    Returns:
        The errors, as the config editor gives them; nothing is written when
        there are any.
    """
    import yaml as _yaml

    from backup_server.config_file import email_errors

    settings = {"email_when": when, "email_summary_day": day, "email_summary_time": at}
    if errors := email_errors(settings):
        return errors
    with _config_lock:
        config = _config_path(app)
        raw = _yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        raw.update(settings)
        write_config(
            config,
            _yaml.dump(raw, default_flow_style=False, allow_unicode=True, sort_keys=False),
            "schedule",
        )
    return []


def remove_schedule(app, task_name: str | None = None) -> None:
    """Remove a schedule from backup_config.yml and register the jobs again.

    When *task_name* is given only that task's schedule override is removed,
    so the task follows the global schedule again. Otherwise the global
    schedule is cleared, and only the tasks with an enabled schedule of their
    own keep a job.

    Args:
        app: The Flask application instance.
        task_name: If set, remove only this task's schedule override.
    """
    import yaml as _yaml

    with _config_lock:
        config = _config_path(app)
        if config.exists():
            try:
                raw = _yaml.safe_load(config.read_text(encoding="utf-8")) or {}
                if task_name:
                    for task in raw.get("tasks", []):
                        if task.get("name") == task_name:
                            task.pop("schedule", None)
                            break
                else:
                    raw.pop("schedule", None)
                write_config(config,
                             _yaml.dump(raw, default_flow_style=False, allow_unicode=True),
                             "schedule")
            except Exception as exc:
                logger.warning("Could not update config when removing schedule: %s", exc)
        # A task whose own schedule is removed follows the global one again
        refresh_jobs(app)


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
    job_id = f"backup_task_{task_name}"
    if sched.get_job(job_id):
        sched.remove_job(job_id)
    sched.add_job(
        _run_backup,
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


def _run_backup(app, task_name: str | list[str] | None = None, *, reserved: bool = False) -> None:
    """Run a backup in the Flask application context, one run at a time.

    Scheduled jobs call this without a reservation and wait for the run slot,
    so tasks whose schedules fire together run one after the other instead of
    being dropped. The "Run now" route reserves the slot first (so it can refuse
    when a backup is running) and passes ``reserved=True``. The slot is released
    when the run ends either way.

    Args:
        app: The Flask application whose configuration and context are used for the backup.
        task_name: The task to run, the tasks to run, or None to run all tasks.
        reserved: True when the caller already holds the run slot.
    """
    if not reserved:
        _run_lock.acquire()
    try:
        _run_backup_locked(app, task_name)
    finally:
        _run_lock.release()


def _run_backup_locked(app, task_name: str | list[str] | None) -> None:
    """Body of ``_run_backup``; the caller holds the run slot."""
    global _current_backup
    with app.app_context():
        config_path = app.config["CONFIG_PATH"]
        settings = {**mail_settings(app), **notify_settings(app)}

        wanted = [task_name] if isinstance(task_name, str) else task_name
        label = f"task '{', '.join(wanted)}'" if wanted else "all tasks"
        logger.info("Scheduled backup starting — %s", label)

        # Read task names for the progress view, in the order they will run
        try:
            import yaml as _yaml
            raw = _yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}
            # Tasks that share a name are one, which is refused
            task_names = list(dict.fromkeys(t["name"] for t in raw.get("tasks") or []
                                            if isinstance(t, dict) and t.get("name")))
            if wanted:
                task_names = [name for name in task_names if name in wanted]
        except Exception:
            task_names = list(wanted or [])

        # The sync script reports its progress in a file in a private folder.
        # Without one (temporary storage full or read-only) the backup still
        # runs; only the sync bar has no counts.
        try:
            progress_dir = tempfile.mkdtemp(prefix="mnemosynce-progress-")
            progress_file = str(Path(progress_dir) / "sync")
        except OSError:
            logger.warning("Cannot create a folder for the sync progress", exc_info=True)
            progress_dir = progress_file = None
        estimates = _load_estimates(app)
        stop = StopSignal()
        # A run can be stopped from the moment it shows
        with _stop_lock:
            state.start(
                task_name=", ".join(task_names) or label,
                estimates=estimates,
                progress_file=progress_file,
                tasks=task_names,
            )
            _current_backup = stop

        try:
            _run_with_live_output(
                app, config_path, settings, task_name=task_name, progress_file=progress_file,
                stop=stop,
            )
            with _stop_lock:
                _current_backup = None
            state.finish(success=True, stopped=stop.asked)
            if stop.asked:
                logger.info("The backup was stopped — %s", label)
            else:
                logger.info("Scheduled backup completed successfully — %s", label)
        except Exception as exc:
            state.add_line(f"[ERROR] {exc}")
            state.finish(success=False)
            logger.error("Scheduled backup failed: %s", exc, exc_info=True)
        finally:
            with _stop_lock:
                _current_backup = None
            if progress_dir:
                shutil.rmtree(progress_dir, ignore_errors=True)


def run_restore(app, restore, work_dir: Path) -> None:
    """Run a restore (``backup_server.restore.Restore``) in the Flask
    application context; the caller reserved the run slot
    (``try_reserve_run``), which is released when the restore ends.

    A restore holds the run slot as a backup does, so a scheduled backup
    waits for it, and the task's lock (``hold_task_lock``), so a backup of the
    task from the command line does not run at the same time. It is written
    down in the restores of the run history as it starts, and again as it
    ends.

    Args:
        app: The Flask application.
        restore: The restore to run.
        work_dir: The task's folder in the local store, which names its lock.
    """
    try:
        _run_restore_locked(app, restore, work_dir)
    finally:
        _run_lock.release()


def _run_restore_locked(app, restore, work_dir: Path) -> None:
    """Body of ``run_restore``; the caller holds the run slot."""
    from backup_server.backup_task import hold_task_lock
    from backup_server.database import LogDB

    with app.app_context():
        state.start(task_name=f"Restore of {restore.path} ({restore.snapshot}) to "
                              f"{restore.task}", kind="restore")
        restore.on_progress = state.restore_progress
        handler = _create_state_handler()
        pkg_logger = _configure_backup_logger(handler)
        status = None
        try:
            with LogDB(str(app.config["DB_PATH"])) as log_db:
                log_db.close_open_restores()
                id_restore = log_db.start_restore(
                    restore.task, restore.now(), restore.snapshot, restore.path,
                    f"{restore.login}:{restore.target}" if restore.login else restore.target,
                    "keep" if restore.keep else "replace",
                )
                with hold_task_lock(work_dir) as locked:
                    if locked:
                        status = restore.run(on_count=lambda c: state.restore_started(
                            c.files, c.size))
                    else:
                        status = restore.refuse(
                            f"A run of task '{restore.task}' is going, from the command "
                            "line: nothing was restored. Try again when it has finished."
                        )
                log_db.end_restore(id_restore, status)
            state.finish(success=bool(status and status["success"]))
        except Exception as exc:
            state.add_line(f"[ERROR] {exc}")
            state.finish(success=False)
            logger.error("The restore failed: %s", exc, exc_info=True)
        finally:
            pkg_logger.removeHandler(handler)


def close_open_restores(app) -> None:
    """Store the restores a restart interrupted as interrupted (see
    ``LogDB.close_open_restores``)."""
    from backup_server.database import LogDB

    db = Path(app.config["DB_PATH"])
    if not db.exists():
        return
    try:
        with LogDB(str(db)) as log_db:
            if closed := log_db.close_open_restores():
                logger.warning("%d restore(s) were interrupted by a restart", closed)
    except Exception:
        logger.warning("Cannot store the restores that were interrupted", exc_info=True)


# What is running, so a person can stop it: the signal of a backup, or a check
# and whether they asked to stop the whole run (the monthly check runs one check
# per task)
_stop_lock = threading.Lock()
_current_backup: StopSignal | None = None
_current_check = None
_stop_checks = threading.Event()


def run_checks(app, checks: list, *, reserved: bool = True, label: str | None = None) -> None:
    """Run checks of snapshots (``backup_server.check.Check``), one after the
    other, in the Flask application context.

    A check holds the run slot as a backup does, so a scheduled backup waits
    for it, and the task's lock (``hold_task_lock``), so a backup of the task
    from the command line does not run at the same time. It is written down
    in the checks of the run history as it starts, and again as it ends. A
    check that finds a fault, or a monthly check that could not be done, is
    told at once (``web.monthly_check.tell_checks``).

    Args:
        app: The Flask application.
        checks: The checks to run, in order.
        reserved: True when the caller reserved the run slot
            (``try_reserve_run``); otherwise this waits for it, as a
            scheduled backup does. It is released when the checks end.
        label: What the progress view calls the run; by default the one check.
    """
    if not reserved:
        _run_lock.acquire()
    try:
        _run_checks_locked(app, checks, label)
    finally:
        _run_lock.release()


def stop_run(run: str | None = None) -> bool:
    """Stop the backup or the check that is running, with the tasks after it.

    Returns at once: the run ends when the step it is on has ended (see
    ``backup_server.stop``).

    Args:
        run: The run to stop, as ``state.snapshot()["run"]`` names it. When
            another one is running by now, nothing is stopped. None for
            whichever is running.

    Returns:
        True when it is stopping.
    """
    with _stop_lock:
        if run is not None and run != state.run:
            return False
        if _current_backup is not None:
            state.stop_requested()
            _current_backup.stop()
            return True
        check = _current_check
        if check is None:
            return False
        _stop_checks.set()
        state.stop_requested()
        check.stop()
        return True


def _run_checks_locked(app, checks: list, label: str | None) -> None:
    """Body of ``run_checks``; the caller holds the run slot."""
    global _current_check
    from backup_server.backup_task import hold_task_lock
    from backup_server.check import REMOTE
    from backup_server.database import LogDB
    from web.monthly_check import tell_checks

    if not checks:
        return
    first = checks[0]
    other = "the remote store" if first.against == REMOTE else "the source"
    with app.app_context():
        state.start(task_name=label or f"Check of {first.snapshot} of {first.task} against "
                                       f"{other}",
                    tasks=[c.task for c in checks] if len(checks) > 1 else None,
                    kind="check")
        _stop_checks.clear()
        handler = _create_state_handler()
        pkg_logger = _configure_backup_logger(handler)
        ended: list[dict] = []
        try:
            with LogDB(str(app.config["DB_PATH"])) as log_db:
                log_db.close_open_checks()
                for index, check in enumerate(checks, start=1):
                    if _stop_checks.is_set():
                        break
                    if len(checks) > 1:
                        state.task_started(check.task, index, len(checks))
                    check.on_progress = state.check_progress
                    id_check = log_db.start_check(check.task, check.now(), check.snapshot,
                                                  check.against, check.monthly)
                    with _stop_lock:
                        _current_check = check
                    try:
                        with hold_task_lock(check.task_dir) as locked:
                            if locked:
                                status = check.run(on_count=lambda c: state.check_started(
                                    c.files, c.size))
                            else:
                                status = check.refuse(
                                    f"A run of task '{check.task}' is going, from the command "
                                    "line: nothing was checked. Try again when it has finished."
                                )
                    finally:
                        with _stop_lock:
                            _current_check = None
                    log_db.end_check(id_check, status)
                    if len(checks) > 1:
                        state.task_ended(check.task, status["success"])
                    ended.append({**status, "id": id_check})
            state.finish(success=bool(ended) and all(s["success"] for s in ended))
        except Exception as exc:
            state.add_line(f"[ERROR] {exc}")
            state.finish(success=False)
            logger.error("The check failed: %s", exc, exc_info=True)
        finally:
            pkg_logger.removeHandler(handler)
        try:
            tell_checks(app, ended)
        except Exception:
            logger.error("Could not email the result of the check", exc_info=True)


def close_open_checks(app) -> None:
    """Store the checks a restart interrupted as interrupted (see
    ``LogDB.close_open_checks``)."""
    from backup_server.database import LogDB

    db = Path(app.config["DB_PATH"])
    if not db.exists():
        return
    try:
        with LogDB(str(db)) as log_db:
            if closed := log_db.close_open_checks():
                logger.warning("%d check(s) were interrupted by a restart", closed)
    except Exception:
        logger.warning("Cannot store the checks that were interrupted", exc_info=True)


def _load_estimates(app) -> dict:
    """Expected seconds per task and step for the progress bars: only the
    backup step, from earlier runs. The sync step reports its own progress."""
    try:
        backup = get_step_estimates(Path(app.config["DB_PATH"]), "backup")
    except Exception:
        logger.warning("Cannot read step durations for the progress view", exc_info=True)
        return {}
    return {task: {"backup": secs} for task, secs in backup.items()}


def _run_with_live_output(
    app,
    config_path,
    mail_settings,
    task_name: str | list[str] | None = None,
    progress_file: str | None = None,
    stop: StopSignal | None = None,
) -> None:
    """Run the backup and mirror log lines into run_state in real time.

    Args:
        app: The Flask application used to provide configuration and context.
        config_path: The path to the backup configuration file.
        mail_settings: The settings of the mail server and the notifications, from
            the app's configuration.
        task_name: If set, only this task, or these tasks, are executed.
        progress_file: File the sync script writes its progress to.
        stop: Ends the run when a person asks for it.
    """
    handler = _create_state_handler()
    pkg_logger = _configure_backup_logger(handler)

    try:
        from backup_server.main import main as run_backup

        run_backup(
            file_config=str(config_path),
            mail_settings=mail_settings,
            task_name=task_name,
            progress_file=progress_file,
            stop=stop,
        )
    finally:
        pkg_logger.removeHandler(handler)


def _create_state_handler() -> _logging.Handler:
    """Create a logging handler that mirrors backup progress into run_state.

    Every record is added to the log in run_state. Records that carry a
    ``progress`` event (see ``BackupTask._event`` and ``main``) also move the
    progress view along: a task starts, a step starts, ends or is skipped.
    """

    class _StateHandler(_logging.Handler):
        """Forwards log records to run_state and updates task and step status."""

        def emit(self, record: _logging.LogRecord) -> None:
            """Add the record to the log and apply its progress event, if any.

            Args:
                record: The log record emitted by the backup_server logger.
            """
            state.add_line(self.format(record))
            _apply_progress_event(getattr(record, "progress", None))

    handler = _StateHandler()
    handler.setFormatter(_logging.Formatter("%(levelname)s %(name)s — %(message)s"))
    handler.setLevel(_logging.DEBUG)
    return handler


def _apply_progress_event(event) -> None:
    """Update run_state from a progress event of the backup engine.

    Args:
        event: The record's ``progress`` dict, or None for an ordinary record.
    """
    if not isinstance(event, dict):
        return
    kind = event.get("event")
    step = event.get("step")
    if kind == "task_start":
        state.task_started(event.get("task"), event.get("index", 0), event.get("total", 0))
    elif kind == "task_end":
        state.task_ended(event.get("task"), success=bool(event.get("success")),
                         stopped=bool(event.get("stopped")))
    elif step not in STEP_NAMES + RESTORE_STEPS + CHECK_STEPS:
        return
    elif kind == "step_start":
        state.step_running(step)
    elif kind == "step_end":
        state.step_done(step, success=bool(event.get("success")),
                        stopped=bool(event.get("stopped")))
    elif kind == "step_skipped":
        state.step_skipped(step)


def _configure_backup_logger(handler: _logging.Handler) -> _logging.Logger:
    """Attach the run_state handler to the backup logger and set its log level.

    This configures the ``backup_server`` logger to emit detailed debug output and
    ensures that every log record flows through the provided handler for progress tracking.

    Args:
        handler: The logging handler that will receive backup log records.

    Returns:
        The configured backup logger so callers can later remove the handler.
    """
    pkg_logger = _logging.getLogger("backup_server")
    pkg_logger.addHandler(handler)
    pkg_logger.setLevel(_logging.DEBUG)
    return pkg_logger


def get_job_status(app) -> dict:
    """Retrieve scheduled job status for all tasks.

    Returns the global schedule config plus a per-task list with each task's
    effective cron and next run time.

    Args:
        app: The Flask application providing configuration and scheduler context.

    Returns:
        A dict with ``global_schedule``, ``tasks`` (list of per-task status
        dicts), ``any_scheduled`` (bool) and ``running`` (bool, true while any
        backup is running).
    """
    sched = get_scheduler()
    global_cfg = load_schedule(app)
    task_schedules = _load_task_schedules(app)

    tasks = []
    for task_name, cron in task_schedules.items():
        job_id = f"backup_task_{task_name}"
        job = sched.get_job(job_id)
        next_run = job.next_run_time if job else None
        task_override = load_task_schedule(app, task_name)
        tasks.append({
            "name": task_name,
            "cron": cron,
            "has_override": bool(task_override),
            "override": task_override,
            "scheduled": job is not None,
            "next_run_iso": next_run.isoformat() if next_run else None,
            "next_run_display": show(next_run) if next_run else "—",
        })

    return {
        "global_schedule": global_cfg,
        "tasks": tasks,
        "any_scheduled": bool(tasks),
        "running": is_run_active(),
    }
