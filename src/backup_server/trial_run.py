"""How a trial of a restore runs, whatever it tries: the files and databases of a task
(``trial``), or the copy of the settings (``settings_trial``). It never raises, can be stopped,
and says how it ended in the same words.
"""

import logging
import time
from collections.abc import Callable

from .stop import Stopped, StopSignal

logger = logging.getLogger(__name__)

STEP = "trial"
STOPPED_TRIAL = "The trial was stopped."


class Ended(Exception):
    """The trial ends here, before everything was tried; the text says why."""


class NothingToTry(Ended):
    """There is nothing to try, which is no failure."""


def cannot_look(why: Exception | str) -> Ended:
    """The trial ends as the remote store did not say what was asked."""
    if isinstance(why, PermissionError):
        why = "the login may not read there"
    return Ended(f"Could not look on the remote store: {why}. Nothing was changed.")


class TrialRun:
    """One trial. ``run()`` never raises; ``stop()`` ends it, from another thread."""

    #: The task that is tried, "" for a trial of something else
    task: str

    def __init__(self, monthly: bool, now: Callable[[], float] = time.time) -> None:
        """
        Args:
            monthly: Whether the monthly check started it, rather than a person.
        """
        self.monthly = monthly
        self.now = now
        self.status: dict = {}
        self._stop = StopSignal()

    def stop(self) -> None:
        """Ask it to stop. It has changed nothing, so that is safe at any moment."""
        self._stop.stop()

    def run(self) -> dict:
        """Try it.

        Returns:
            The status: ``success`` (no fault was found), ``completed`` (everything was tried),
            ``stopped``, ``nothing`` (there was nothing to try), ``faults`` (how many),
            ``message``, ``monthly`` and ``dt_start``/``dt_end``, with what the kind of trial
            adds to it.
        """
        s = self.status = {
            "monthly": self.monthly, "dt_start": self.now(), "dt_end": None, "success": False,
            "completed": False, "stopped": False, "nothing": False, "faults": 0,
            "message": None, **self._more()}
        self._event(self._start_text(), "step_start")
        try:
            message = self._try()
            s["completed"] = True
            s["message"] = message
        except Stopped:
            s["stopped"] = True
            s["message"] = STOPPED_TRIAL
        except NothingToTry as exc:
            s["completed"] = s["nothing"] = True
            s["message"] = str(exc)
        except Ended as exc:
            s["message"] = str(exc)
        except Exception as exc:  # it is written down whatever happens
            logger.exception("The trial stopped on an error")
            s["message"] = f"The trial stopped on an error: {exc}"
        s["dt_end"] = self.now()
        s["success"] = s["completed"] and not s["faults"]
        level = logging.INFO if s["success"] or s["stopped"] else logging.ERROR
        self._event(s["message"], "step_end", success=s["success"], stopped=s["stopped"],
                    level=level)
        return s

    def _more(self) -> dict:
        """What the status has next to what every trial has, as it is at the start."""
        raise NotImplementedError

    def _start_text(self) -> str:
        raise NotImplementedError

    def _try(self) -> str:
        """Try it, and count the ``faults``. Returns how it went."""
        raise NotImplementedError

    def _event(self, message: str, event: str, level: int = logging.INFO, **fields) -> None:
        """Log *message* with a progress event, as ``BackupTask._event`` does."""
        progress = {"event": event, "task": self.status.get("task"), "step": STEP, **fields}
        logger.log(level, message, extra={"progress": progress})
