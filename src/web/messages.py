"""What the engine says, in the language of the page (``backup_server.messages``)."""

from backup_server import messages
from backup_server.language import speaking
from backup_server.trial_report import about
from web.i18n import _, language


def stored(message: str | None) -> str:
    """A message of the engine in the language of the page."""
    with speaking(language()):
        return messages.translated(message)


def busy_text() -> str:
    """Why something cannot start now: one thing runs at a time (``web.runs``)."""
    return _("Another run is going; try again when it has finished.")


def tried_name(task: str) -> str:
    """What a trial of a restore tried: the task, or for ``""`` the copy of the settings."""
    with speaking(language()):
        return about({"task": task})


def step_name(name: str) -> str:
    """A step of a run, as the history shows it."""
    with speaking(language()):
        return messages.step_name(name)


def run_shown(snapshot: dict) -> dict:
    """The state of a run (``RunState.snapshot``) with its names in the language of the page. What
    is tried next to the tasks is no task: the copy of the settings."""
    task = snapshot["task"]
    return {**snapshot, "task_name": stored(snapshot["task_name"]) or None,
            "task": {**task, "name": stored(task["name"]) or None}}
