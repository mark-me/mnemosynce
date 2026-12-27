import argparse
import logging
import os
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

from config import get_config

from . import settings_copy
from .backup_task import BackupTask, ended_by_error, refused_task
from .config_file import DEFAULT_EMAIL_WHEN, email_addresses, sync_bandwidth_limit
from .config_problem import read_and_tell
from .database import LOCAL, LogDB
from .email_report import EmailReport, run_failed
from .language import of_config, speaking
from .logging_config import setup_logging
from .mail_server import MailSettingsError, mail_server
from .notify import email_failed, find_notifier, notify
from .retention import policy_of
from .run_warning import failed_run
from .stop import StopSignal
from .store_marker import open_store
from .task_lock import task_lock_held

logger = logging.getLogger(__name__)


def delete_logs(lst_task_status: list) -> None:
    """Remove step log files and their zipped equivalents after the email is sent.

    Args:
        lst_task_status (list): Task run statuses.
    """
    for task in lst_task_status:
        for step in task["steps"]:
            if "file_log" not in step:
                continue
            file_log: Path = step["file_log"]
            if file_log.exists():
                file_log.unlink()
            file_zip = file_log.parent / f"{file_log.stem}.zip"
            if file_zip.exists():
                file_zip.unlink()
    for leftover in [Path("log.zip"), Path("log.json.zip")]:
        if leftover.exists():
            leftover.unlink()


def _capture_run_log(log_path: Path, start_pos: int) -> Path:
    """Extract log entries written since start_pos into a temporary file.

    Returns a NamedTemporaryFile path containing only this run's log lines.
    The caller is responsible for deleting it after the email is sent.
    """
    tmp = tempfile.NamedTemporaryFile(
        mode="wb", suffix=".json", prefix="run_log_", delete=False
    )
    try:
        with open(log_path, "rb") as f:
            f.seek(start_pos)
            tmp.write(f.read())
    except OSError:
        pass
    finally:
        tmp.close()
    return Path(tmp.name)


def main(
    file_config: str,
    mail_settings: Mapping[str, str] | None = None,
    task_name: str | list[str] | None = None,
    progress_file: str | None = None,
    stop: StopSignal | None = None,
) -> None:
    """Run backup tasks, and tell how they went: a report by email, and a
    notification when something failed.

    When *task_name* is given only that task, or those tasks, are executed, in
    config order; otherwise all tasks in the config are run in order.

    A task with a setting that cannot be used does not run, and fails with that
    as its reason. An error that nothing expected ends only the task it is in.
    Both are stored and told as any failed run, and the tasks after it run. A
    configuration that cannot be used at all is told at once (``config_problem``).

    Each run is written down as it starts, so one that is interrupted can be
    found later. First, runs that were interrupted before are stored as such;
    the report mentions them, and runs the schedule missed, once.

    Args:
        file_config (str): Path to the YAML configuration file.
        mail_settings: The settings of the mail server (see
            ``backup_server.mail_server``) and of the notifications (see
            ``backup_server.notify``); by default the environment. The web app
            passes its own copy of them.
        task_name (str | list[str] | None): If set, run only the task with
            this name, or the tasks with these names.
        progress_file (str | None): File for the sync script's progress, which
            the web app shows; see ``BackupTask``.
        stop (StopSignal | None): Ends the run when it is asked to stop: the
            task it is on (see ``BackupTask``) and those after it. Nothing is
            reported then, unless a task that ended before it failed: the
            person who stopped it knows.

    Raises:
        ValueError: If *task_name* is set and names a task that does not exist.
        Exception: As ``ConfigFile.read``, when the configuration cannot be used.
    """
    setup_logging()
    if mail_settings is None:
        mail_settings = os.environ

    # Record the current end of the log file so we can later extract only the
    # entries written during this run.
    app_log_path = Path("log.json").resolve()
    log_start_pos = app_log_path.stat().st_size if app_log_path.exists() else 0

    cfg = get_config()
    config = read_and_tell(file_config, mail_settings, Path(cfg.DB_PATH).parent)
    backup = config.backup_config

    # Filter to the requested task when a name is supplied.
    tasks_to_run = backup["tasks"]
    if task_name is not None:
        wanted = [str(name) for name in
                  (task_name if isinstance(task_name, (list, tuple)) else [task_name])]
        tasks_to_run = [t for t in tasks_to_run if t["name"] in wanted]
        missing = set(wanted) - {t["name"] for t in tasks_to_run}
        if missing or not wanted:
            # Raise rather than return: a caller asked for this task (the web app
            # validated it, then the config changed), and must see a failed run.
            raise ValueError(f"No task named {', '.join(sorted(missing))!r} in the config")

    run_log_path: Path | None = None
    with LogDB(cfg.DB_PATH) as log_db, tempfile.TemporaryDirectory() as no_store:
        log_db.close_interrupted_runs(task_lock_held)
        lst_task_status = []
        total = len(tasks_to_run)
        for index, task_config in enumerate(tasks_to_run, start=1):
            name = task_config["name"]
            if stop and stop.asked:
                logger.info("Task '%s' not started: the run was stopped", name)
                continue
            logger.info(
                "Task '%s' starting (%d of %d)", name, index, total,
                extra={"progress": {"event": "task_start", "task": name,
                                    "index": index, "total": total}},
            )
            started = time.time()
            try:
                if errors := config.refused_tasks.get(name):
                    status = refused_task(name, started, errors[0])
                else:
                    status = _run_task(task_config, backup, cfg, log_db, Path(no_store),
                                       progress_file, stop)
            except Exception as exc:
                # Before the task could start, such as on a setting that cannot be used
                status = ended_by_error({"name": name, "dt_task_start": started}, exc)
            except BaseException:
                # The program ends: store the run as interrupted now, rather
                # than when the server starts again.
                log_db.close_interrupted_runs(task_lock_held)
                raise
            stopped = bool(status.get("stopped"))
            logger.info(
                "Task '%s' %s", name,
                "succeeded" if status["success"] else "was stopped" if stopped else "failed",
                extra={"progress": {"event": "task_end", "task": name,
                                    "success": bool(status["success"]), "stopped": stopped}},
            )
            log_db.add_task_run(status)
            lst_task_status.append(status)

        # With the run in its history. The person who stopped the run waits for its end
        no_copy = None
        if not (stop and stop.asked):
            no_copy = _copy_settings(Path(file_config), backup, cfg, stop)

        run_log_path = _capture_run_log(app_log_path, log_start_pos)
        ended = [status for status in lst_task_status if not status.get("stopped")]
        if stop and stop.asked and all(status["success"] for status in ended):
            logger.info("Nothing reported: the run was stopped")
        else:
            _report(backup, mail_settings, log_db, ended, run_log_path, no_copy)

    delete_logs(lst_task_status=lst_task_status)
    if run_log_path and run_log_path.exists():
        run_log_path.unlink()


def _copy_settings(config: Path, backup: dict, cfg, stop: StopSignal | None) -> str | None:
    """Send the encrypted copy of the settings to the remote store, when there is to be one.
    Whatever goes wrong with it, the run goes on: the backups are there.

    Returns:
        Why there is no new copy, or None.
    """
    try:
        server = settings_copy.Server(config, Path(cfg.SSH_KEY_DIR), Path(cfg.DB_PATH))
        return settings_copy.make(server, backup, stop)
    except Exception as exc:
        # Such as a data folder that is full
        logger.exception("The copy of the settings stopped on an error")
        return f"The copy of the settings could not be made: {exc}"


def _run_task(
    task_config: dict, backup: dict, cfg, log_db: LogDB, no_store: Path,
    progress_file: str | None, stop: StopSignal | None,
) -> dict:
    """Run one task of the configuration, and return its status. *no_store* is
    where it has its files while the local store is refused."""
    # Before anything is written there: its drive may not be mounted
    refused = open_store(log_db, LOCAL, backup["dir_backup_local"])
    if refused:
        task_work_dir = no_store
    else:
        task_work_dir = Path(backup["dir_backup_local"].rstrip("/")) / task_config["name"]
        task_work_dir.mkdir(parents=True, exist_ok=True)
    task = BackupTask(
        task=task_config,
        dir_local=backup["dir_backup_local"],
        dir_remote=backup["dir_backup_remote"],
        work_dir=task_work_dir,
        ssh_config_file=cfg.SSH_CONFIG_PATH,
        progress_file=Path(progress_file) if progress_file else None,
        on_change=log_db.open_run,
        bandwidth_limit=sync_bandwidth_limit(backup, task_config),
        stop=stop,
        log_db=log_db,
        policy=policy_of(backup, task_config),
    )
    return task.refuse(refused) if refused else task.start()


def _report(
    backup: dict, settings: Mapping[str, str], log_db: LogDB, lst_task_status: list,
    run_log_path: Path, no_copy: str | None = None,
) -> None:
    """Tell how the run went: by email (``_email_report``), and with a
    notification when something failed, an earlier run was interrupted or
    missed, or the email could not be sent.

    The two do not wait for each other. The notices were told when either got
    through; otherwise they wait for the next run. *no_copy* is why there is no
    new copy of the settings, which the email says when there is one.
    """
    notices = log_db.unreported_notices()
    checks, trials = log_db.unreported_checks(), log_db.trials.unreported()
    chosen = of_config(backup)
    # Made before the report, which adds the steps that did not run
    with speaking(chosen):
        note = failed_run(lst_task_status, notices) if run_failed(lst_task_status, notices) \
            else None
    addresses = email_addresses(backup)
    emailed = None
    if addresses is not None:
        try:
            with speaking(chosen):
                emailed = _email_report(backup, addresses, settings, log_db, lst_task_status,
                                        notices, checks, run_log_path, no_copy, trials)
        except Exception:
            # Such as a full disk, where the logs are zipped: the notification still goes
            logger.exception("Could not make the back-up report")
            emailed = False
        if emailed is False:
            with speaking(chosen):
                note = note.without_email() if note else email_failed("report")
    told = notify(settings, note) if note else False

    # Nobody to tell: the notices are not kept for the day there is
    nobody = addresses is None and find_notifier(settings) == (None, None)
    if emailed or told or nobody:
        log_db.mark_reported([notice["id"] for notice in notices])
    # A notification does not name the checks and the trials: they wait for an
    # email. One that failed was told when it ended.
    if emailed or addresses is None:
        log_db.mark_checks_reported([check["id"] for check in checks])
        log_db.trials.mark_reported([trial["id"] for trial in trials])


def _email_report(
    backup: dict, addresses: tuple[str, str], settings: Mapping[str, str], log_db: LogDB,
    lst_task_status: list, notices: list, checks: list, run_log_path: Path,
    no_copy: str | None = None, trials: list | None = None,
) -> bool | None:
    """Email the report of the run, when ``email_when`` asks for one.

    With ``every_run`` every run is reported; with ``failures`` and with
    ``weekly`` (whose summary the web app sends) only a run in which something
    failed, or after an earlier run was interrupted or missed.

    Returns:
        True when it was sent, False when it could not be, which is logged,
        and None when there was nothing to email.
    """
    when = backup.get("email_when", DEFAULT_EMAIL_WHEN)
    if when != "every_run" and not run_failed(lst_task_status, notices):
        logger.info("No report emailed: nothing failed, and email_when is '%s'", when)
        return None
    sender, report = addresses
    if not sender or not report:
        logger.error("Could not send the back-up report: email_sender or email_report is empty")
        return False
    try:
        server = mail_server(settings, sender)
    except MailSettingsError as exc:
        logger.error("Could not send the back-up report: %s", exc)
        return False
    email = EmailReport(
        email_sender=sender,
        email_recipient=report,
        email_admin=backup["email_admin"],
        db_log=log_db,
        send=server.send,
        app_log=run_log_path,
    )
    return email.send_mail(lst_task_status=lst_task_status, notices=notices, checks=checks,
                           no_copy=no_copy, trials=trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file_config", help="Path to the configuration file")
    parser.add_argument("--task", default=None, help="Run only the named task")
    args = parser.parse_args()
    main(file_config=args.file_config, task_name=args.task)
