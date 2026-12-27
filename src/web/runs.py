"""Running backups, checks, restores and trials of a restore, one at a time.

The one place for a run, whoever started it: a schedule (``web.scheduler``), the monthly check
or a person. It holds the run slot, so two never go at once, and what is running, so a person
can stop it. The progress of a run goes to ``web.run_state``, for the progress view.

Free of Flask imports, and it knows nothing of the schedules: ``web.scheduler`` uses this
module, never the other way round.
"""

import logging
import shutil
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from backup_server.stop import StopSignal
from web.config_file import read_file, tasks_of
from web.dashboard_data import get_step_estimates
from web.mail import mail_settings, notify_settings
from web.run_kinds import CHECKS, TRIALS, RunKind
from web.run_state import CHECK_STEPS, RESTORE_STEPS, STEP_NAMES, TRIAL_STEPS, state

logger = logging.getLogger(__name__)

# Held for the whole of a backup run, whoever started it (scheduler or the
# "Run now" button): backups share run_state and the task data, so only one may
# run at a time. Gunicorn runs one worker process, so a process lock is enough.
_run_lock = threading.Lock()


def try_reserve_run() -> bool:
    """Reserve the backup run slot without waiting.

    On success the caller owns the slot and must hand it to
    ``run_backup(..., reserved=True)``, or give it back with ``release_run``.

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


def run_backup(app, task_name: str | list[str] | None = None, *, reserved: bool = False) -> None:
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
    """Body of ``run_backup``; the caller holds the run slot."""
    global _current_backup
    with app.app_context():
        config_path = app.config["CONFIG_PATH"]
        settings = {**mail_settings(app), **notify_settings(app)}

        wanted = [task_name] if isinstance(task_name, str) else task_name
        label = f"task '{', '.join(wanted)}'" if wanted else "all tasks"
        logger.info("Scheduled backup starting — %s", label)

        # Read task names for the progress view, in the order they will run
        file = read_file(app)
        if file.error or not file.exists:
            task_names = list(wanted or [])
        else:
            # Tasks that share a name are one, which is refused
            task_names = list(dict.fromkeys(t["name"] for t in tasks_of(file.settings)
                                            if t.get("name") and isinstance(t["name"], str)))
            if wanted:
                task_names = [name for name in task_names if name in wanted]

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
    ends. One from the remote store can be stopped until all is fetched.

    Args:
        app: The Flask application.
        restore: The restore to run, or a ``RemoteRestore``.
        work_dir: The task's folder in the local store, which names its lock.
    """
    try:
        _run_restore_locked(app, restore, work_dir)
    finally:
        _run_lock.release()


def _run_restore_locked(app, restore, work_dir: Path) -> None:
    """Body of ``run_restore``; the caller holds the run slot."""
    global _current_restore
    from backup_server.backup_task import hold_task_lock
    from backup_server.database import LogDB
    from backup_server.remote_restore import RemoteRestore

    with app.app_context():
        # It can be stopped from the moment it shows
        with _stop_lock:
            state.start(task_name=f"Restore of {restore.path} ({restore.snapshot}) to "
                                  f"{restore.task}", kind="restore", steps=restore.steps)
            _current_restore = restore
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
                    remote=isinstance(restore, RemoteRestore),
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
            # As for a backup: a stop is no failure
            stopped = bool(status.get("stopped"))
            state.finish(success=status["success"] or stopped, stopped=stopped)
        except Exception as exc:
            state.add_line(f"[ERROR] {exc}")
            state.finish(success=False)
            logger.error("The restore failed: %s", exc, exc_info=True)
        finally:
            with _stop_lock:
                _current_restore = None
            pkg_logger.removeHandler(handler)


def close_open_restores(app) -> None:
    """Store the restores a restart interrupted as interrupted (see
    ``LogDB.close_open_restores``), and remove what one fetched to the data folder."""
    from backup_server.database import LogDB
    from backup_server.remote_restore import remove_fetched

    db = Path(app.config["DB_PATH"])
    try:
        remove_fetched(db.parent)
    except OSError as exc:
        logger.warning("Cannot remove what a restore left in the data folder: %s", exc)
    if not db.exists():
        return
    try:
        with LogDB(str(db)) as log_db:
            if closed := log_db.close_open_restores():
                logger.warning("%d restore(s) were interrupted by a restart", closed)
    except Exception:
        logger.warning("Cannot store the restores that were interrupted", exc_info=True)


# What is running, so a person can stop it: the signal of a backup, a restore, or the check or
# trial that is going and whether more are to come (each month there is one per task), with
# whether they asked to stop the whole run
_stop_lock = threading.Lock()
_current_backup: StopSignal | None = None
_current_restore = None
_current_job = None
_jobs_left = False
_stop_jobs = threading.Event()


def run_checks(app, checks: list, *, reserved: bool = True, label: str | None = None) -> bool:
    """Run checks of snapshots (``backup_server.check.Check``); see ``_run_in_turn``."""
    return _run_in_turn(app, CHECKS, checks, reserved, label)


def run_trials(app, trials: list, *, reserved: bool = True, label: str | None = None) -> bool:
    """Run trials of a restore (``web.trials``); see ``_run_in_turn``."""
    return _run_in_turn(app, TRIALS, trials, reserved, label)


def _run_in_turn(app, kind: RunKind, jobs: list, reserved: bool, label: str | None) -> bool:
    """Run the jobs of a kind, one after the other, in the Flask application context.

    They hold the run slot as a backup does, so a scheduled backup waits for them, and each the
    lock of its task, so a backup of the task from the command line does not run at the same
    time. Each is written down in the run history as it starts, and again as it ends. One that
    failed, or a monthly one that could not be done, is told at once (``RunKind.tell``).

    Args:
        app: The Flask application.
        jobs: The checks or trials to run, in order.
        reserved: True when the caller reserved the run slot
            (``try_reserve_run``); otherwise this waits for it, as a
            scheduled backup does. It is released when they end.
        label: What the progress view calls the run; by default the one job.

    Returns:
        Whether it ran without a person stopping it.
    """
    if not reserved:
        _run_lock.acquire()
    try:
        return _run_in_turn_locked(app, kind, jobs, label)
    finally:
        _run_lock.release()


def start_in_background(run: Callable, app, *args) -> bool:
    """Reserve the run slot and call ``run(app, *args)``, one of the functions here, in a thread of
    its own.

    Returns:
        False when another run holds the slot: nothing was started.
    """
    if not try_reserve_run():
        return False
    try:
        threading.Thread(target=run, args=(app, *args), daemon=True, name=run.__name__).start()
    except Exception:
        release_run()
        raise
    return True


def stop_run(run: str | None = None) -> bool:
    """Stop the backup, the check or the trial that is running, with the tasks after it, or the
    restore that is still fetching.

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
        if _current_restore is not None:
            stops = _current_restore.stop()
            if stops:
                state.stop_requested()
            return stops
        if _current_job is None and not _jobs_left:
            return False
        _stop_jobs.set()
        state.stop_requested()
        if _current_job is not None:
            _current_job.stop()
        return True


def _run_in_turn_locked(app, kind: RunKind, jobs: list, label: str | None) -> bool:
    """Body of ``_run_in_turn``; the caller holds the run slot."""
    global _current_job, _jobs_left
    from backup_server.database import LogDB

    if not jobs:
        return True
    names = [kind.job_name(job) for job in jobs]
    several = len(jobs) > 1
    with app.app_context():
        # It can be stopped from the moment it shows
        with _stop_lock:
            state.start(task_name=label or kind.label(jobs[0]), tasks=names if several else None,
                        kind=kind.name)
            _stop_jobs.clear()
            _jobs_left = True
        handler = _create_state_handler()
        pkg_logger = _configure_backup_logger(handler)
        ended: list[dict] = []
        stopped = False
        try:
            with LogDB(str(app.config["DB_PATH"])) as log_db:
                kind.close_open(log_db)
                for index, (name, job) in enumerate(zip(names, jobs, strict=True), start=1):
                    # A stop comes before this, and ends the run here, or after it, and
                    # ends this job
                    with _stop_lock:
                        if _stop_jobs.is_set():
                            break
                        _current_job = job
                        _jobs_left = index < len(jobs)
                    if several:
                        state.task_started(name, index, len(jobs))
                    id_job = kind.start(log_db, job)
                    try:
                        status = {**kind.do(job), "task": job.task, "id": id_job}
                    finally:
                        with _stop_lock:
                            _current_job = None
                    kind.end(log_db, id_job, status)
                    if several:
                        state.task_ended(name, status["success"],
                                         stopped=status["stopped"] and not status["faults"])
                    ended.append(status)
            # As for a backup: a stop is no failure, but what failed before it is
            stopped = len(ended) < len(jobs) or any(s["stopped"] for s in ended)
            state.finish(
                success=all(s["success"] or (s["stopped"] and not s["faults"]) for s in ended),
                stopped=stopped)
        except Exception as exc:
            state.add_line(f"[ERROR] {exc}")
            state.finish(success=False)
            logger.error("The %s failed: %s", kind.name, exc, exc_info=True)
        finally:
            with _stop_lock:
                _current_job, _jobs_left = None, False
            pkg_logger.removeHandler(handler)
        try:
            kind.tell(app, ended)
        except Exception:
            logger.error("Could not tell the result of the %s", kind.name, exc_info=True)
    return not stopped


def close_open_jobs(app) -> None:
    """Store the checks and the trials a restart interrupted as interrupted."""
    from backup_server.database import LogDB

    db = Path(app.config["DB_PATH"])
    if not db.exists():
        return
    for kind in (CHECKS, TRIALS):
        try:
            with LogDB(str(db)) as log_db:
                if closed := kind.close_open(log_db):
                    logger.warning("%d %s(s) were interrupted by a restart", closed, kind.name)
        except Exception:
            logger.warning("Cannot store each %s that was interrupted", kind.name, exc_info=True)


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
        from backup_server.main import main as run_engine

        run_engine(
            file_config=str(config_path),
            mail_settings=mail_settings,
            task_name=task_name,
            progress_file=progress_file,
            stop=stop,
        )
    finally:
        pkg_logger.removeHandler(handler)


def _create_state_handler() -> logging.Handler:
    """Create a logging handler that mirrors backup progress into run_state.

    Every record is added to the log in run_state. Records that carry a
    ``progress`` event (see ``BackupTask._event`` and ``main``) also move the
    progress view along: a task starts, a step starts, ends or is skipped.
    """

    class _StateHandler(logging.Handler):
        """Forwards log records to run_state and updates task and step status."""

        def emit(self, record: logging.LogRecord) -> None:
            """Add the record to the log and apply its progress event, if any.

            Args:
                record: The log record emitted by the backup_server logger.
            """
            state.add_line(self.format(record))
            _apply_progress_event(getattr(record, "progress", None))

    handler = _StateHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s — %(message)s"))
    handler.setLevel(logging.DEBUG)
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
    elif step not in STEP_NAMES + RESTORE_STEPS + CHECK_STEPS + TRIAL_STEPS:
        return
    elif kind == "step_start":
        state.step_running(step)
    elif kind == "step_end":
        state.step_done(step, success=bool(event.get("success")),
                        stopped=bool(event.get("stopped")))
    elif kind == "step_skipped":
        state.step_skipped(step)


def _configure_backup_logger(handler: logging.Handler) -> logging.Logger:
    """Attach the run_state handler to the backup logger and set its log level.

    This configures the ``backup_server`` logger to emit detailed debug output and
    ensures that every log record flows through the provided handler for progress tracking.

    Args:
        handler: The logging handler that will receive backup log records.

    Returns:
        The configured backup logger so callers can later remove the handler.
    """
    pkg_logger = logging.getLogger("backup_server")
    pkg_logger.addHandler(handler)
    pkg_logger.setLevel(logging.DEBUG)
    return pkg_logger
