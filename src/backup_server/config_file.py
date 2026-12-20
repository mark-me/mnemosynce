import logging
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

# How long a task's before_backup command may run, in seconds, unless the task
# sets before_backup_timeout
DEFAULT_BEFORE_BACKUP_TIMEOUT = 3600


# When reports are emailed (email_when): after every run, only when something
# failed, or in a weekly summary plus an email when something failed
EMAIL_WHEN = ("every_run", "failures", "weekly")
DEFAULT_EMAIL_WHEN = "every_run"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DEFAULT_SUMMARY_DAY = "monday"
DEFAULT_SUMMARY_TIME = "08:00"


def summary_time(value) -> tuple[int, int] | None:
    """The hour and minute of ``email_summary_time``, or None when it is not a time.

    YAML reads an unquoted time such as ``8:30`` as a number in base 60 (510),
    so a whole number is taken as minutes after midnight.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        hour, minute = divmod(value, 60)
    elif isinstance(value, str) and len(parts := value.strip().split(":")) == 2 \
            and all(part.isdigit() for part in parts):
        hour, minute = int(parts[0]), int(parts[1])
    else:
        return None
    return (hour, minute) if 0 <= hour < 24 and 0 <= minute < 60 else None


def email_errors(config: dict) -> list[str]:
    """Check when reports are emailed: ``email_when``, and the day and time
    of the weekly summary, ``email_summary_day`` and ``email_summary_time``.
    All three are optional.

    Returns:
        Human-readable errors; empty when they are absent or valid.
    """
    errors = []
    if "email_when" in config and config["email_when"] not in EMAIL_WHEN:
        errors.append(
            f"email_when must be one of {', '.join(EMAIL_WHEN)}, not '{config['email_when']}'."
        )
    day = config.get("email_summary_day")
    if "email_summary_day" in config and (not isinstance(day, str) or day.lower() not in WEEKDAYS):
        errors.append(f"email_summary_day must be a day of the week, such as monday, not '{day}'.")
    if "email_summary_time" in config and summary_time(config["email_summary_time"]) is None:
        errors.append(
            f"email_summary_time must be a time such as \"08:00\", "
            f"not '{config['email_summary_time']}'."
        )
    return errors


# How many days ahead the local store warns that it will be full
DEFAULT_STORE_WARNING_DAYS = 14


def store_warning_errors(config: dict) -> list[str]:
    """Check ``store_warning_days``: warn when the local store would be full
    within this many days at the current pace. Optional; a whole number of
    days, 1 or more.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    days = config.get("store_warning_days")
    if "store_warning_days" in config and (
        isinstance(days, bool) or not isinstance(days, int) or days < 1
    ):
        return ["store_warning_days must be a whole number of days, 1 or more."]
    return []


def stale_after_errors(task: dict) -> list[str]:
    """Check a task's ``stale_after_days``: after how many days without a
    successful run the task is late. Optional; a whole number of days, 1 or more.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    if "stale_after_days" not in task:
        return []
    days = task["stale_after_days"]
    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        return [f"Task '{task.get('name', '?')}': stale_after_days must be a whole number "
                f"of days, 1 or more."]
    return []


def before_backup_errors(task: dict) -> list[str]:
    """Check a task's ``before_backup`` command and its timeout.

    Both are optional. ``before_backup`` is a shell command, run before the
    backup step on the machine of the task's source; ``before_backup_timeout``
    is how long it may run, in whole seconds.

    Args:
        task: One task from the configuration.

    Returns:
        Human-readable errors; empty when both are absent or valid.
    """
    name = task.get("name", "?")
    errors = []
    if "before_backup" in task:
        command = task["before_backup"]
        if not isinstance(command, str) or not command.strip():
            errors.append(f"Task '{name}': before_backup must be a command (text).")
    if "before_backup_timeout" in task:
        timeout = task["before_backup_timeout"]
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            errors.append(
                f"Task '{name}': before_backup_timeout must be a whole number of seconds above 0."
            )
        elif "before_backup" not in task:
            errors.append(f"Task '{name}': before_backup_timeout is set without before_backup.")
    return errors


class ConfigFile:
    """Load and validate backup configuration from a YAML file on disk.

    This helper encapsulates reading the config, checking that required
    fields and task definitions are present, and exposing the resulting
    dictionary to the rest of the backup server.
    """

    def __init__(self, file_config: str):
        """Initialise a ConfigFile wrapper around a YAML backup configuration.

        This stores the path to the configuration file and prepares an empty
        in-memory dictionary that will later hold the parsed configuration.

        Args:
            file_config (str): Filesystem path to the YAML backup configuration file.
        """
        self._file_config = Path(file_config)
        self.backup_config = {}

    def read(self) -> dict:
        """Load and validate the backup configuration from the YAML file.

        This parses the config file into a Python dictionary, checks that
        all required top-level and task-level fields are present, and
        returns the validated configuration for use by the backup runner.

        Returns:
            dict: The fully validated backup configuration loaded from disk.

        Raises:
            FileNotFoundError: If the configuration file does not exist.
            KeyError: If required configuration keys are missing.
        """
        if not self._file_config.exists():
            msg = f"Config file '{self._file_config}' does not exist."
            logger.error(msg)
            raise FileNotFoundError(msg)
        logger.info(f"Reading backup config from '{self._file_config}'")
        with open(self._file_config, encoding="utf-8") as file:
            self.backup_config = yaml.load(file, Loader=yaml.Loader)
        self._check_minimal_requirements()
        self._check_tasks_structure()
        return self.backup_config

    def _assert_keys(self, d: dict, required_keys: list, context: str) -> None:
        """Raise if any required keys are missing from d.

        Args:
            d (dict): The dictionary to check.
            required_keys (list): Keys that must be present.
            context (str): Human-readable label used in the error message.
        """
        if missing := [k for k in required_keys if k not in d]:
            msg = f"Missing entries {missing} in {context}"
            logger.error(msg)
            raise KeyError(msg)

    def _check_minimal_requirements(self) -> None:
        """Validate that the top-level backup configuration has all required fields.

        This checks for mandatory keys such as backup directories, email addresses,
        and the task list, and normalises the optional admin email setting.

        Raises:
            KeyError: If any of the required top-level configuration keys are missing.
        """
        self._assert_keys(
            self.backup_config,
            ["dir_backup_local", "dir_backup_remote", "email_sender", "email_report", "tasks"],
            context=f"file '{self._file_config}'",
        )
        # Admin email defaults to empty when absent or same as report address
        if "email_admin" not in self.backup_config:
            self.backup_config["email_admin"] = ""
        elif self.backup_config["email_admin"] == self.backup_config["email_report"]:
            self.backup_config["email_admin"] = ""
        if errors := email_errors(self.backup_config) + store_warning_errors(self.backup_config):
            msg = " ".join(errors)
            logger.error(msg)
            raise ValueError(msg)

    def _check_tasks_structure(self) -> None:
        """Validate the structure of each task entry in the backup configuration.

        This ensures required fields are present for every task and logs
        helpful information or warnings when optional fields are missing.
        Per-task ``schedule`` sections are validated and normalised the same
        way as the top-level schedule.

        Raises:
            KeyError: If any task is missing mandatory keys such as ``name`` or ``dir_source``.
            ValueError: If two tasks have the same name. The name identifies a
                task everywhere (its working directory, its run history, its
                schedule), so two tasks cannot share one. Also when a task's
                ``before_backup`` or ``before_backup_timeout`` is invalid.
        """
        global_schedule = self.backup_config.get("schedule")
        names = [t.get("name") for t in self.backup_config["tasks"] if isinstance(t, dict)]
        duplicates = sorted({n for n in names if n is not None and names.count(n) > 1})
        if duplicates:
            msg = (
                f"Task names must be unique in '{self._file_config}'; "
                f"used more than once: {', '.join(duplicates)}"
            )
            logger.error(msg)
            raise ValueError(msg)
        for task in self.backup_config["tasks"]:
            logger.info(f"Found task '{task['name']}'")
            self._assert_keys(
                task,
                ["name", "dir_source"],
                context=f"task in file '{self._file_config}'",
            )
            if errors := before_backup_errors(task) + stale_after_errors(task):
                msg = " ".join(errors)
                logger.error(msg)
                raise ValueError(msg)
            if "excludes" not in task:
                logger.warning(f"No excludes defined for task '{task['name']}'")
            # Normalise per-task schedule: absent → inherit global; present → validate
            if "schedule" not in task:
                task["_effective_schedule"] = global_schedule
            elif isinstance(task["schedule"], dict) and task["schedule"].get("cron"):
                sched = task["schedule"]
                sched.setdefault("enabled", True)
                task["_effective_schedule"] = sched
            else:
                logger.warning(
                    f"Task '{task['name']}' has an invalid schedule section — "
                    "falling back to global schedule"
                )
                task["_effective_schedule"] = global_schedule
