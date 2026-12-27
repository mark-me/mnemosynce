"""Tells at once that the configuration cannot be used, or that a task in it cannot run.

A task with a wrong setting has a failed run, which is told as any other. What is wrong with the
configuration as a whole has no run to be told with: it keeps every task from running, and a task
without a name has nothing to call its run by. ``read_and_tell`` sends an email, when the addresses
can still be read, and a notification: once a day for the same problems, as each task has a
schedule of its own and would tell them again.
"""

import logging
import time
from collections.abc import Mapping
from email.mime.text import MIMEText
from pathlib import Path

import yaml

from .config_file import ConfigFile, SettingsError, email_addresses
from .email_report import send_message
from .language import N_, _, of_config, speaking
from .mail_server import MailSettingsError, mail_server
from .messages import translated
from .notify import Notification, notify

logger = logging.getLogger(__name__)

# Next to the database: when the problems were told, and which
STATE_FILE = "config_problem"
# Under a day, so a schedule that runs every day tells them every day
_REPEAT_SECONDS = 23 * 3600

NOTHING_RUNS = N_("No backup can run: the configuration has a mistake")
NOT_ALL_RUN = N_("Not every task can run: the configuration has a mistake")


def read_and_tell(file_config: str, settings: Mapping[str, str], data: Path) -> ConfigFile:
    """Read the configuration, and tell what keeps it, or a task without a name, from being used.

    Args:
        file_config: The configuration file.
        settings: The settings of the mail server and of the notifications.
        data: The folder that keeps when the problems were told.

    Raises:
        Exception: As ``ConfigFile.read``, when the configuration cannot be used.
    """
    config = ConfigFile(file_config=file_config)
    try:
        config.read()
    except Exception as exc:
        problems = exc.errors if isinstance(exc, SettingsError) else [_in_words(exc)]
        logger.error("The configuration cannot be used: %s", " ".join(problems))
        _tell(NOTHING_RUNS, problems, config.backup_config, settings, data / STATE_FILE)
        raise
    if config.problems:
        _tell(NOT_ALL_RUN if config.backup_config["tasks"] else NOTHING_RUNS, config.problems,
              config.backup_config, settings, data / STATE_FILE)
    else:
        (data / STATE_FILE).unlink(missing_ok=True)
    return config


def _in_words(exc: Exception) -> str:
    """What is wrong. Not the text of the YAML parser: it quotes the file, which can hold a
    password."""
    if isinstance(exc, yaml.YAMLError):
        mark = getattr(exc, "problem_mark", None)
        where = f": see line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        return f"The file is not valid YAML{where}."
    if isinstance(exc, UnicodeDecodeError):
        return "The file is not text in UTF-8."
    if isinstance(exc, OSError) and exc.strerror:
        return f"The file cannot be read: {exc.strerror}."
    # The text of a KeyError is the message in quotes
    return str(exc.args[0]) if exc.args else type(exc).__name__


def _tell(title: str, problems: list[str], config, settings: Mapping[str, str],
          state: Path) -> None:
    """Send the email and the notification, unless they were sent in the last day. Never raises:
    the tasks that can run still do."""
    text = "\n".join([title, *problems])
    try:
        if _told(state) == text:
            logger.info("Told already: %s", title)
            return
        # In the language it still names; a file that cannot be read names none
        with speaking(of_config(config)):
            note = Notification("configuration", _(title),
                                tuple(translated(problem) for problem in problems))
        emailed = None
        if isinstance(config, dict) and (addresses := email_addresses(config)):
            emailed = _email(addresses, config, title, problems, settings)
            if not emailed:
                note = note.without_email()
        if notify(settings, note) or emailed:
            state.write_text(f"{time.time():.0f}\n{text}", encoding="utf-8")
    except Exception:
        logger.exception("Could not tell that the configuration has a mistake")


def _told(state: Path) -> str | None:
    """What was told in the last day."""
    try:
        when, _, text = state.read_text(encoding="utf-8").partition("\n")
        return text if 0 <= time.time() - float(when) < _REPEAT_SECONDS else None
    except (OSError, ValueError):
        return None


def compose(title: str, problems: list[str], sender: str, recipients: list[str]) -> MIMEText:
    """The email about *problems*, in the language in use."""
    message = MIMEText("\n".join([
        f"{_(title)}.", "", *(f"- {translated(problem)}" for problem in problems), "",
        _("Correct it in the web UI, under Settings, or in backup_config.yml itself. While it is "
          "not, you get this message once a day at most."), ""]))
    message["From"], message["To"] = sender, ", ".join(recipients)
    message["Subject"] = _(title)
    return message


def _email(addresses: tuple, config: dict, title: str, problems: list[str],
           settings: Mapping[str, str]) -> bool:
    """Email the problems; True when it was sent."""
    sender, report = addresses
    if not isinstance(sender, str) or not isinstance(report, str) or not sender or not report:
        logger.error("Cannot email about the configuration: email_sender or email_report is empty")
        return False
    try:
        server = mail_server(settings, sender)
    except MailSettingsError as exc:
        logger.error("Could not email about the configuration: %s", exc)
        return False
    recipients, admin = [report], config.get("email_admin")
    if isinstance(admin, str) and admin and admin != report:
        recipients.append(admin)
    with speaking(of_config(config)):
        message = compose(title, problems, sender, recipients)
    return send_message(server.send, sender, recipients, message.as_string(), "configuration")
