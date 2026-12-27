import logging
import re
from pathlib import Path

import yaml

from .dumps import before_name, dump_errors, each_before, is_dump_settings, list_errors
from .language import languages
from .locations import own_snapshots
from .retention import LEAST, RULES, is_count

logger = logging.getLogger(__name__)

# How long a task's before_backup command may run, in seconds, unless the task
# sets before_backup_timeout
DEFAULT_BEFORE_BACKUP_TIMEOUT = 3600


# What a configuration needs at least, and the two addresses that are there
# together or not at all
REQUIRED_KEYS = ["dir_backup_local", "dir_backup_remote", "tasks"]
EMAIL_KEYS = ["email_sender", "email_report"]

# When reports are emailed (email_when): after every run, only when something
# failed, or in a weekly summary plus an email when something failed
EMAIL_WHEN = ("every_run", "failures", "weekly")
DEFAULT_EMAIL_WHEN = "every_run"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DEFAULT_SUMMARY_DAY = "monday"
DEFAULT_SUMMARY_TIME = "08:00"


def schedule_on(schedule) -> bool:
    """Whether a ``schedule`` section runs: a cron expression and
    ``enabled: true``. Without ``enabled`` it does not run; the configuration
    editor refuses such a section."""
    return isinstance(schedule, dict) and schedule.get("enabled") is True \
        and isinstance(schedule.get("cron"), str) and bool(schedule["cron"].strip())


def task_cron(task: dict, global_schedule) -> str | None:
    """The cron expression *task* runs at, or None when it runs only by hand:
    its own schedule when it has one, otherwise the global schedule, each only
    when it is switched on (``schedule_on``)."""
    own = task.get("schedule")
    schedule = own if own else global_schedule
    return schedule["cron"].strip() if schedule_on(schedule) else None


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


def email_addresses(config: dict) -> tuple[str, str] | None:
    """The address reports are from and the one they go to, ``email_sender``
    and ``email_report``; None when email is off: neither is filled in.

    One of them can be empty in a configuration that an earlier version took:
    reports then cannot be sent.
    """
    sender, report = (str(config.get(key) or "").strip()
                      for key in ("email_sender", "email_report"))
    return (sender, report) if sender or report else None


def email_address_errors(config: dict) -> list[str]:
    """Check that ``email_sender`` and ``email_report`` are both filled in, or
    neither: without them no email is sent.

    Returns:
        Human-readable errors; empty when they are both there or both absent.
    """
    addresses = email_addresses(config)
    if addresses is None or all(addresses):
        return []
    there, missing = ("email_sender", "email_report") if addresses[0] \
        else ("email_report", "email_sender")
    return [f"{there} is set without {missing}: fill in both, or leave out both "
            "to send no email."]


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


def monthly_check_errors(config: dict) -> list[str]:
    """Check ``monthly_check``: whether the newest snapshot of each task is
    checked against the remote store every month. Optional; true or false.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    if "monthly_check" in config and not isinstance(config["monthly_check"], bool):
        return [f"monthly_check must be true or false, not '{config['monthly_check']}'."]
    return []


def language_errors(config: dict) -> list[str]:
    """Check ``language``: the language of the emails and notifications. Optional. Only the
    editor refuses one that does not exist: a run goes on in English
    (``backup_server.language.of_config``).

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    if "language" in config and config["language"] not in list(languages()):
        return [f"language must be one of {', '.join(languages())}, not '{config['language']}'."]
    return []


def retention_errors(settings: dict) -> list[str]:
    """Check ``retention``, in the settings for all tasks or in those of one: how many days,
    weeks, months and years of snapshots are kept. Optional, and so is each number.

    Args:
        settings: The configuration without its tasks, or one task.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    if "retention" not in settings:
        return []
    prefix = "" if "tasks" in settings else f"Task '{settings.get('name', '?')}': "
    policy = settings["retention"]
    if not isinstance(policy, dict):
        return [f"{prefix}retention must have numbers of its own, such as daily: 7, each on a "
                "line that starts further to the right."]
    errors = []
    for rule, count in policy.items():
        if rule not in RULES:
            errors.append(f"{prefix}retention has no setting '{rule}'; it takes "
                          f"{', '.join(RULES)}.")
        elif not is_count(rule, count):
            errors.append(f"{prefix}retention: {rule} must be a whole number of {LEAST[rule]} or "
                          f"more, not '{count}'.")
    return errors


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


# sync_bandwidth_limit: a number with one of rsync's units, K, M or G (1024,
# 1024², 1024³ bytes; KB, MB, GB are powers of 1000, KiB, MiB, GiB of 1024),
# such as 500K or 1.5M, or 0 for no limit. rsync reads a number without a unit
# as KiB, so 5000000 would be about 5 GB/s: the config refuses it. The number
# is bounded (and so is the text before it is matched), so a long value from
# the config editor cannot make the match slow.
_BANDWIDTH_RE = re.compile(
    r"(?P<number>\d{1,9}(?:\.\d{1,3})?)(?P<unit>[KMG])(?P<base>B|iB)?", re.IGNORECASE
)
_BANDWIDTH_MAX_LENGTH = 20
_BANDWIDTH_POWER = {"k": 1, "m": 2, "g": 3}
# The smallest limit rsync takes, in bytes per second
_BANDWIDTH_MIN = 512


def bandwidth_limit_bytes(value) -> int | None:
    """The bytes per second of a ``sync_bandwidth_limit``, 0 for no limit.

    Returns:
        The limit, or None when it is not one rsync takes with a unit.
    """
    if isinstance(value, bool):
        return None
    if value == 0 or (isinstance(value, str) and value.strip() == "0"):
        return 0
    if not isinstance(value, str) or len(value) > _BANDWIDTH_MAX_LENGTH:
        return None
    if not (match := _BANDWIDTH_RE.fullmatch(value.strip())):
        return None
    base = 1000 if (match["base"] or "").lower() == "b" else 1024
    limit = int(float(match["number"]) * base ** _BANDWIDTH_POWER[match["unit"].lower()])
    return limit if limit >= _BANDWIDTH_MIN else None


def bandwidth_limit_errors(config: dict) -> list[str]:
    """Check ``sync_bandwidth_limit``, at the top and in each task. Optional.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    hint = "a speed such as 500K or 5M (bytes per second, at least 512), or 0 for no limit"
    errors = []
    top = config.get("sync_bandwidth_limit")
    if "sync_bandwidth_limit" in config and bandwidth_limit_bytes(top) is None:
        errors.append(f"sync_bandwidth_limit must be {hint}, not '{top}'.")
    tasks = config.get("tasks")
    for task in tasks if isinstance(tasks, list) else []:
        if isinstance(task, dict) and "sync_bandwidth_limit" in task \
                and bandwidth_limit_bytes(task["sync_bandwidth_limit"]) is None:
            errors.append(
                f"Task '{task.get('name', '?')}': sync_bandwidth_limit must be {hint}, "
                f"not '{task['sync_bandwidth_limit']}'."
            )
    return errors


def sync_bandwidth_limit(config: dict, task: dict) -> str | None:
    """The limit for the sync of *task*, as rsync's ``--bwlimit`` takes it:
    the task's ``sync_bandwidth_limit``, else the one at the top of *config*.

    Returns:
        The limit as written, or None for no limit (none set, or 0).
    """
    value = task.get("sync_bandwidth_limit", config.get("sync_bandwidth_limit"))
    if value is None or not bandwidth_limit_bytes(value):
        return None
    return str(value).strip()


def before_backup_errors(task: dict) -> list[str]:
    """Check a task's ``before_backup`` command and its timeout.

    Both are optional. ``before_backup`` is a shell command, run before the
    backup step on the machine of the task's source, dump settings that
    write one (see ``dumps``), or a list of these; ``before_backup_timeout``
    is how long it may run, a list as a whole, in whole seconds.

    Args:
        task: One task from the configuration.

    Returns:
        Human-readable errors; empty when both are absent or valid.
    """
    name = task.get("name", "?")
    errors = []
    in_list = isinstance(task.get("before_backup"), list)
    if in_list and not task["before_backup"]:
        errors.append(f"Task '{name}': before_backup is an empty list; leave it out to run "
                      f"nothing.")
    for number, one in enumerate(each_before(task), 1):
        command = one["before_backup"]
        if is_dump_settings(command):
            errors.extend(dump_errors(one, number if in_list else None))
        elif not isinstance(command, str) or not command.strip():
            errors.append(
                f"Task '{name}': {before_name(number if in_list else None)} must be a command "
                f"(text), or a database with its settings."
            )
    if in_list and not errors and isinstance(task.get("dir_source"), str):
        errors.extend(list_errors(task))
    if "before_backup_timeout" in task:
        timeout = task["before_backup_timeout"]
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            errors.append(
                f"Task '{name}': before_backup_timeout must be a whole number of seconds above 0."
            )
        elif "before_backup" not in task:
            errors.append(f"Task '{name}': before_backup_timeout is set without before_backup.")
    return errors


def text_list(value) -> list:
    """A setting that is a list of texts as a list: none, a list, or one text, which is one
    item."""
    if not value:
        return []
    return value if isinstance(value, list) else [value]


def name_errors(task: dict) -> list[str]:
    """Check a task's ``name``: a text that can be the name of a folder.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    if "name" not in task:
        return []
    name = task["name"]
    if not isinstance(name, str):
        return [f"Task '{name}': name must be text; put it in quotes."]
    if not name.strip() or "/" in name or name in (".", "..") or "\0" in name:
        return [f"Task '{name}': name must be the name of a folder: not empty, without a slash, "
                "and not . or .."]
    return []


def text_list_errors(task: dict, setting: str) -> list[str]:
    """Check a setting of a task that is a list of texts, or one text. Optional.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    prefix = f"Task '{task.get('name', '?')}': {setting}"
    errors = []
    for item in text_list(task.get(setting)):
        if item is None:
            errors.append(f"{prefix} has an empty item: remove its dash (-).")
        elif isinstance(item, (dict, list)):
            errors.append(f"{prefix} must be a list of names, each on a line of its own that "
                          "starts with a dash (-).")
        elif not isinstance(item, str):
            errors.append(f"{prefix} has '{item}', which is not text; put it in quotes.")
    return errors


def source_errors(config: dict, task: dict) -> list[str]:
    """Check a task's ``dir_source``: a text, and not the folder where its own snapshots go,
    as each backup would then copy those before it.

    Returns:
        Human-readable errors; empty when it is absent or valid.
    """
    if "dir_source" not in task:
        return []
    name, source = task.get("name", "?"), task["dir_source"]
    if not isinstance(source, str) or not source.strip():
        return [f"Task '{name}': dir_source must be a folder, such as /home/me or "
                "user@host:/home/me."]
    stores = [store for key in ("dir_backup_local", "dir_backup_remote")
              if isinstance(store := config.get(key), str)]
    if own_snapshots(source, str(name), stores):
        return [f"Task '{name}': dir_source is the folder where its snapshots go; choose the "
                "folder with your own files."]
    return []


def task_errors(config: dict, task: dict) -> list[str]:
    """Everything that is wrong with the settings of one *task* of *config*, but for its
    schedule. The engine does not run such a task, and the editor does not save it."""
    return (name_errors(task) + source_errors(config, task) + text_list_errors(task, "excludes")
            + text_list_errors(task, "keep_large_files") + before_backup_errors(task)
            + stale_after_errors(task) + retention_errors(task)
            + bandwidth_limit_errors({"tasks": [task]}))


class SettingsError(ValueError):
    """Settings that concern every task and cannot be used; *errors* says what is wrong."""

    def __init__(self, errors: list[str]):
        super().__init__(" ".join(errors))
        self.errors = errors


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
        # What is wrong with a task, by its name: such a task does not run,
        # and the others do
        self.refused_tasks: dict[str, list[str]] = {}
        # What is wrong with the tasks that have no name to be refused by
        self.problems: list[str] = []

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
            ValueError: If the file is not made of settings, or one that
                concerns every task cannot be used.
            yaml.YAMLError: If the file is not valid YAML.
        """
        if not self._file_config.exists():
            msg = f"Config file '{self._file_config}' does not exist."
            logger.error(msg)
            raise FileNotFoundError(msg)
        logger.info(f"Reading backup config from '{self._file_config}'")
        with open(self._file_config, encoding="utf-8") as file:
            self.backup_config = yaml.load(file, Loader=yaml.Loader)
        if not isinstance(self.backup_config, dict):
            raise ValueError("The configuration must be made of settings, each written as "
                             "name: value.")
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

        This checks for mandatory keys such as backup directories and the task
        list, and normalises the optional admin email setting. The addresses of
        the reports are optional, but one asks for the other.

        Raises:
            KeyError: If any of the required top-level configuration keys are missing.
        """
        self._assert_keys(
            self.backup_config,
            REQUIRED_KEYS + (EMAIL_KEYS if email_addresses(self.backup_config) else []),
            context=f"file '{self._file_config}'",
        )
        # Admin email defaults to empty when absent or same as report address
        if "email_admin" not in self.backup_config:
            self.backup_config["email_admin"] = ""
        elif self.backup_config["email_admin"] == self.backup_config.get("email_report"):
            self.backup_config["email_admin"] = ""
        if errors := (
            email_errors(self.backup_config)
            + store_warning_errors(self.backup_config)
            + bandwidth_limit_errors({**self.backup_config, "tasks": []})
            + monthly_check_errors(self.backup_config)
            + retention_errors({**self.backup_config, "tasks": []})
        ):
            logger.error(" ".join(errors))
            raise SettingsError(errors)

    def _check_tasks_structure(self) -> None:
        """Validate the structure of each task entry in the backup configuration.

        This ensures required fields are present for every task and logs
        helpful information or warnings when optional fields are missing.
        Per-task ``schedule`` sections are validated and normalised the same
        way as the top-level schedule.

        A task with a setting that cannot be used goes into ``refused_tasks``;
        the name of one that is a number becomes text, for the history. So do
        tasks that share a name, as one: the name identifies a task everywhere
        (its working directory, its run history, its schedule). A task without
        a name is left out, and told in ``problems``.

        Raises:
            ValueError: If ``tasks`` is not a list.
        """
        listed = self.backup_config["tasks"] or []
        if not isinstance(listed, list):
            raise ValueError("'tasks' must be a list, in which each task starts with a dash (-).")
        tasks: dict[str, dict] = {}
        shared = set()
        for number, task in enumerate(listed, start=1):
            if not isinstance(task, dict) or task.get("name") in (None, ""):
                self.problems.append(f"Task {number} in the list has no name, so it does not run.")
                logger.error(self.problems[-1])
            elif str(task["name"]) in tasks:
                shared.add(str(task["name"]))
            else:
                tasks[str(task["name"])] = task
        self.backup_config["tasks"] = list(tasks.values())
        for task in tasks.values():
            logger.info(f"Found task '{task['name']}'")
            errors = task_errors(self.backup_config, task)
            if "dir_source" not in task:
                errors.append(f"Task '{task['name']}': dir_source is missing.")
            task["name"] = str(task["name"])
            if task["name"] in shared:
                errors = [f"Task '{task['name']}': another task has the same name; give each a "
                          "name of its own."]
            if errors:
                logger.error("Task '%s' does not run: %s", task["name"], " ".join(errors))
                self.refused_tasks[task["name"]] = errors
            if "excludes" not in task:
                logger.warning(f"No excludes defined for task '{task['name']}'")
