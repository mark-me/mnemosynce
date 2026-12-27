"""Reading ``backup_config.yml``, for the whole web UI.

A file that is missing or has nothing in it yet gives no settings. One that cannot be used, as it
is not YAML, has no settings in it or cannot be read at all, gives none either and says what is
wrong with it, so a page can show that: a mistake in the file never stops a page.

The backup engine reads the file for itself (``backup_server.config_file``), and refuses to run
with one it cannot use. ``web.config_text`` changes the text, ``web.config_history`` writes it.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from web.i18n import _

logger = logging.getLogger(__name__)


class NoSettings(ValueError):
    """The YAML is right, and it is not made of settings, such as a list."""


@dataclass(frozen=True)
class ConfigFile:
    """The configuration as it was read once.

    Attributes:
        exists: Whether there is a file.
        text: Its text; empty when there is none, or it cannot be read.
        settings: The settings in it; empty when there are none, or it cannot be used.
        error: Why it cannot be used; None when it can, and when there is no file.
    """
    exists: bool = False
    text: str = ""
    settings: dict = field(default_factory=dict)
    error: Exception | None = None

    @property
    def readable(self) -> bool:
        """Whether ``text`` is what is in the file. Nothing may be written when it is not: it
        would replace what nobody has seen."""
        return not isinstance(self.error, (OSError, UnicodeDecodeError))

    @property
    def problem(self) -> str | None:
        """What is wrong with it, in the language of the page."""
        return problem_text(self.error) if self.error else None

    @property
    def line(self) -> int | None:
        """The line of the mistake, when the YAML does not parse."""
        mark = getattr(self.error, "problem_mark", None)
        return mark.line + 1 if mark else None


def read_file(app) -> ConfigFile:
    """The configuration of *app*: its text, its settings and what is wrong with it."""
    try:
        text = Path(app.config["CONFIG_PATH"]).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ConfigFile()
    except (OSError, UnicodeDecodeError) as exc:
        return ConfigFile(exists=True, error=exc)
    settings, error = parse(text)
    return ConfigFile(exists=True, text=text, settings=settings, error=error)


def read_config(app) -> dict:
    """The settings alone; empty when the file is missing or cannot be used."""
    return read_file(app).settings


def parse(text: str) -> tuple[dict, Exception | None]:
    """The settings in *text*, a configuration, and why it cannot be used."""
    try:
        settings = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError) as exc:  # a ValueError for such as 2027-13-45, a date
        return {}, exc
    if settings is None:
        return {}, None
    return (settings, None) if isinstance(settings, dict) else ({}, NoSettings())


def tasks_of(settings: dict) -> list[dict]:
    """The tasks in *settings*, without what is no task: a list may hold anything."""
    tasks = settings.get("tasks")
    return [t for t in tasks if isinstance(t, dict)] if isinstance(tasks, list) else []


def task_named(settings: dict, name: str) -> dict | None:
    """The task called *name* in *settings*, or None."""
    return next((t for t in tasks_of(settings) if t.get("name") == name), None)


def problem_text(error: Exception) -> str:
    """Why a configuration cannot be used, in words of our own: the parser's text quotes the
    file, which can hold a password, so it goes to the log and not into a page or an answer."""
    logger.debug("Configuration refused: %s", error)
    if isinstance(error, NoSettings):
        return _("The configuration must be made of settings, each written as name: value.")
    if isinstance(error, UnicodeDecodeError):
        return _("The configuration file is not text in UTF-8: save it as UTF-8 on the server.")
    if isinstance(error, OSError):
        return _("The configuration file cannot be read: check on the server that it is a file, "
                 "and that Mnemosynce may read it.")
    if not isinstance(error, yaml.YAMLError):
        return _("The configuration has a value that cannot be read, such as a date that does "
                 "not exist.")
    mark = getattr(error, "problem_mark", None)
    if mark is None:
        return _("YAML syntax error: the text is not valid YAML.")
    return _("YAML syntax error on line %(line)s, column %(column)s: check the indentation, "
             "a missing colon, or a quote that is not closed.",
             line=int(mark.line) + 1, column=int(mark.column) + 1)
