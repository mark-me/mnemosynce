import logging
import smtplib
import time
from collections.abc import Callable
from datetime import datetime
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .check_report import describe_checks
from .database import LogDB
from .email_message import both_parts
from .language import N_, _, ngettext, unix_moment
from .messages import step_name, translated
from .pins import PINNED_TODAY
from .space import SPACE_STEP
from .stop import PREVIOUS_FAILED
from .trial_report import describe_trials

logger = logging.getLogger(__name__)

_EXPECTED_STEPS = ["backup", "retention", "sync"]


def enrich_task_status(lst_task_status: list, db_log: LogDB) -> list:
    """Add timing fields, last-success info, and fill in missing steps.

    This is a pure data-shaping step that does not belong inside EmailReport.

    Args:
        lst_task_status (list): Raw task status dicts from BackupTask.start().
        db_log (LogDB): Database used to look up last successful run timestamps.

    Returns:
        list: Enriched copies of the task status dicts.
    """
    dict_last_success = db_log.get_tasks_last_success()
    for status in lst_task_status:
        elapsed = status["dt_task_end"] - status["dt_task_start"]
        status["time_task_elapsed"] = time.strftime("%H:%M:%S", time.gmtime(elapsed))
        status["dt_task_end"] = datetime.fromtimestamp(status["dt_task_end"])
        status["dt_task_start"] = datetime.fromtimestamp(status["dt_task_start"])

        last_ts = dict_last_success.get(status["name"])
        status["dt_last_success"] = (
            datetime.fromtimestamp(last_ts) if last_ts else status["dt_task_end"]
        )
        status["days_since_last_success"] = (status["dt_task_end"] - status["dt_last_success"]).days

        # Fill in steps that were never reached so templates always see all three
        present = {step["step"] for step in status["steps"]}
        for name in _EXPECTED_STEPS:
            if name not in present:
                status["steps"].append({"step": name, "success": False, "time_elapsed": N_("N/A")})
    return lst_task_status


_MISSED_REASONS = {
    "down": N_("Mnemosynce was not running"),
    "late": N_("Mnemosynce would have started it more than five minutes late"),
    "busy": N_("the previous run of the task was still going"),
    "queued": N_("the previous run of the task was still waiting for another task's run to "
                 "finish"),
}


def describe_notices(notices: list) -> list[dict]:
    """Interrupted and missed runs as lines, in the language in use.

    Args:
        notices (list): From ``LogDB.unreported_notices``.

    Returns:
        list[dict]: Per notice ``task``, ``when`` (a time in the server's time
        zone, with its abbreviation) and ``text``.
    """
    lines = []
    for notice in notices:
        when = unix_moment(notice["dt"])
        if notice["kind"] == "interrupted":
            text = _("The run that started at %(when)s was interrupted during the %(step)s step",
                     when=when, step=step_name(notice["detail"]))
        else:
            text = _("The scheduled run of %(when)s did not run: %(reason)s", when=when,
                     reason=_(_MISSED_REASONS.get(notice["detail"], notice["detail"])))
        lines.append({"task": notice["task"], "when": when, "text": text})
    return lines


def describe_failures(lst_task_status: list) -> list[dict]:
    """Why steps failed, as lines for the report, in the language in use: ``task``,
    ``step`` and ``text``. Without the steps after one that failed, which did not run."""
    return [{"task": task["name"], "step": step_name(step["step"]),
             "text": translated(step["skip_reason"])}
            for task in lst_task_status for step in task["steps"]
            if step_failed(step) and step.get("skip_reason") not in (None, PREVIOUS_FAILED)]


def describe_pinned(lst_task_status: list) -> list[str]:
    """The tasks that made no backup, as their snapshot of the day is pinned."""
    return [task["name"] for task in lst_task_status
            if any(step.get("skip_reason") == PINNED_TODAY for step in task["steps"])]


# Gmail's maximum message size is 25 MB. The limit below is applied to the
# compressed zip size, since JSON log files compress at roughly 10:1.
# 20 MB compressed leaves headroom for the HTML body and step log attachments.
_MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024  # 20 MB (compressed)

# Delivers a message: (sender, recipients, message) -> None. MailServer.send
# is one; tests pass their own to capture what would be sent.
Send = Callable[[str, list[str], str], None]


def step_failed(step: dict) -> bool:
    """Whether a step of the backup failed. Counting the space is not part of
    the backup: when only that failed, the dashboard shows it."""
    return not step.get("success") and step["step"] != SPACE_STEP


def run_failed(lst_task_status: list, notices: list) -> bool:
    """Whether a run is worth an email when only failures are, and a
    notification: a task or one of its steps failed, or an earlier run was
    interrupted or missed."""
    return bool(notices) or any(
        not task["success"] or any(step_failed(step) for step in task["steps"])
        for task in lst_task_status
    )


def send_message(send: Send, sender: str, recipients: list[str], message: str, what: str) -> bool:
    """Send a message, and log the outcome instead of raising.

    A report that cannot be sent must not undo the run it reports on: the
    run is stored already, and the next report or the dashboard shows it.

    Args:
        what: What the message is, for the log, such as "back-up report".

    Returns:
        bool: True when the message was sent.
    """
    log_ctx = f"{what} email to {', '.join(recipients)} from '{sender}'"
    try:
        send(sender, recipients, message)
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        logger.error(f"Could not send {log_ctx}: {type(exc).__name__}: {exc}")
        return False
    logger.info(f"Sent {log_ctx}")
    return True


class EmailReport:
    def __init__(
        self,
        email_sender: str,
        email_recipient: str,
        db_log: LogDB,
        send: Send,
        email_admin: str = "",
        app_log: Path = None,
    ) -> None:
        """
        Args:
            email_sender (str): The address the report is from.
            email_recipient (str): Primary recipient of the report.
            db_log (LogDB): Shared database instance for last-success lookups.
            send: Delivers the message: ``MailServer.send``, or in tests a
                  callable that captures it. Signature: (sender, recipients, message).
            email_admin (str): Gets a copy (CC) when something failed; leave empty to skip.
            app_log (Path): Path to the application log file to attach. Defaults
                            to log.json in cwd. Override in tests to use a tmp file.
        """
        self._email_sender = email_sender
        self._email_recipient = email_recipient
        self._email_admin = email_admin
        self._db_log = db_log
        self._send = send
        self._app_log = app_log or Path("log.json").resolve()

    def send_mail(self, lst_task_status: list, notices: list | None = None,
                  checks: list | None = None, no_copy: str | None = None,
                  trials: list | None = None) -> bool:
        """Create and send an email reporting on the task execution, in the language in use.

        Args:
            lst_task_status (list): Dictionaries for each task execution.
            notices (list | None): Earlier runs that were interrupted or missed,
                from ``LogDB.unreported_notices``, for a section of their own.
            checks (list | None): Checks of snapshots since the last report.
            no_copy (str | None): Why there is no new copy of the settings on the
                remote store. The backups are there, so the report is not of a failure.
            trials (list | None): Trials of a restore since the last report.

        Returns:
            bool: True when the email was sent.
        """
        message = self._compose_mail(lst_task_status, notices or [], checks or [], no_copy,
                                     trials or [])
        recipients = [self._email_recipient]
        if message["CC"]:
            recipients.append(message["CC"])
        return send_message(
            self._send, self._email_sender, recipients, message.as_string(), "back-up report"
        )

    def _compose_mail(self, lst_task_status: list, notices: list | None = None,
                      checks: list | None = None, no_copy: str | None = None,
                      trials: list | None = None) -> MIMEMultipart:
        """Compose and return the MIME message: the text in both its forms, then the logs.

        Args:
            lst_task_status (list): Dictionaries for each task execution.
            notices (list | None): Earlier runs that were interrupted or missed.
            checks (list | None): Checks of snapshots since the last report,
                from ``LogDB.unreported_checks``.
            no_copy (str | None): Why there is no new copy of the settings.
            trials (list | None): Trials of a restore since the last report,
                from ``LogDB.trials``.
        """
        lines_checks = describe_checks(checks or [])
        not_completed = describe_notices(notices or [])
        lst_task_status = enrich_task_status(lst_task_status, self._db_log)
        failures = describe_failures(lst_task_status)
        backup_success = all(item["success"] for item in lst_task_status)

        message = MIMEMultipart("mixed")
        message["From"] = self._email_sender
        message["To"] = self._email_recipient
        if not backup_success and self._email_admin:
            message["CC"] = self._email_admin
        subject = _("Back-up succeeded") if backup_success else _("Backup FAILED")
        if not_completed:
            subject += " · " + ngettext("%(num)s earlier run did not complete",
                                        "%(num)s earlier runs did not complete",
                                        len(not_completed))
        message["Subject"] = subject

        message.attach(both_parts("status", {
            "tasks": lst_task_status, "failures": failures, "not_completed": not_completed,
            "pinned": describe_pinned(lst_task_status), "pinned_today": translated(PINNED_TODAY),
            "checks": lines_checks, "trials": describe_trials(trials or []),
            "step_name": step_name, "no_copy": translated(no_copy)}))

        self._add_attachment(message, self._app_log)
        for task in lst_task_status:
            for step in task["steps"]:
                if not step["success"] and "file_log" in step:
                    self._add_attachment(message, step["file_log"])

        return message

    def _add_attachment(self, message: MIMEMultipart, file: Path) -> None:
        """Zip a file and attach it to the message, skipping files that are too large.

        The size limit is applied to the compressed zip rather than the raw file,
        since JSON log files typically compress at 10:1 or better.

        Args:
            message (MIMEMultipart): The message to attach to.
            file (Path): The file to zip and attach.
        """
        file = file.resolve()
        if not file.exists():
            logger.warning(f"Attachment '{file}' not found, skipping")
            return
        file_zip = file.parent / f"{file.stem}.zip"
        if file_zip.exists():
            file_zip.unlink()
        with ZipFile(file_zip, mode="w", compression=ZIP_DEFLATED, compresslevel=9) as zf:
            zf.write(file, arcname=file.name)
        compressed_size = file_zip.stat().st_size
        if compressed_size > _MAX_ATTACHMENT_BYTES:
            file_zip.unlink()
            logger.warning(
                f"Attachment '{file}' compresses to {compressed_size:,} bytes, "
                f"exceeds {_MAX_ATTACHMENT_BYTES:,} byte limit — skipping"
            )
            return
        with open(file_zip, "rb") as fh:
            attached = MIMEApplication(fh.read(), Name=file_zip.name)
        attached.add_header("Content-Disposition", "attachment", filename=file_zip.name)
        message.attach(attached)
