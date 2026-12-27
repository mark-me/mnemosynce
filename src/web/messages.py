"""What the engine says, in the language of the page (``backup_server.messages``)."""

from backup_server import messages
from backup_server.language import speaking
from web.i18n import language


def stored(message: str | None) -> str:
    """A message of the engine in the language of the page."""
    with speaking(language()):
        return messages.translated(message)


def step_name(name: str) -> str:
    """A step of a run, as the history shows it."""
    with speaking(language()):
        return messages.step_name(name)


def run_shown(snapshot: dict) -> dict:
    """The state of a run (``RunState.snapshot``) with its name in the language of the page."""
    return {**snapshot, "task_name": stored(snapshot["task_name"]) or None}
