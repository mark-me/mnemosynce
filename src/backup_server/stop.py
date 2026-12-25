"""Stopping a run that is going, as a person asks for it in the web UI.

The web app gives a run a ``StopSignal`` and calls ``stop()``. The run looks at
it between its steps, and runs the commands that may be stopped through
``run()``: it asks the command and everything it started to end (SIGTERM). The
backup and sync scripts then clean up and leave every snapshot whole. The
retention does not run through it: it is short, and always finishes.
"""

import contextlib
import os
import signal
import subprocess
import threading
import time

# How often a running command looks whether it must stop, and is asked again
_TICK_SECONDS = 0.5

# Why a step did not run after one that failed
PREVIOUS_FAILED = "Previous step failed"

# Why a step of a stopped run has no result
STOPPED_STEP = "Stopped during this step"
NOT_RUN_STEP = "Not run: the run was stopped"
STOPPED_SPACE = "Not counted: the run was stopped"


class Stopped(Exception):
    """Work was ended because the run was asked to stop."""


class StopSignal:
    """Whether a run was asked to stop; ``run`` ends a command when it was."""

    def __init__(self) -> None:
        self._asked = threading.Event()

    def stop(self) -> None:
        """Ask the run to stop. Returns at once: the run ends when its step has."""
        self._asked.set()

    @property
    def asked(self) -> bool:
        """Whether the run was asked to stop."""
        return self._asked.is_set()

    def check(self) -> None:
        """Raise ``Stopped`` when the run was asked to stop, for work that is
        done here rather than by a command."""
        if self._asked.is_set():
            raise Stopped

    def run(self, cmd: list, *, capture_output: bool = True, text: bool = False,
            errors: str | None = None,
            env: dict | None = None, input: str | bytes | None = None,
            timeout: float | None = None,
            kill_after: float | None = None) -> subprocess.CompletedProcess:
        """Run *cmd* as ``subprocess.run`` does, and end it when the run is
        asked to stop.

        The command gets a session of its own, so the signal reaches all it
        started. It is sent again until the command ended: a script can start
        a program just after the first one.

        Args:
            kill_after: End the command by force this many seconds after it
                was asked to stop. None: never, as a script may need its time
                to clean up.

        Raises:
            subprocess.TimeoutExpired: It ran longer than *timeout*; it was ended.
            OSError: It could not be started.
        """
        if self.asked:
            empty = "" if text else b""
            return subprocess.CompletedProcess(cmd, -signal.SIGTERM, empty, empty)
        pipe = subprocess.PIPE if capture_output else None
        started = time.monotonic()
        asked_at = None
        with subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
            stdout=pipe, stderr=pipe, text=text, errors=errors, env=env,
            start_new_session=True,
        ) as proc:
            try:
                while True:
                    try:
                        stdout, stderr = proc.communicate(input, timeout=_TICK_SECONDS)
                        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
                    except subprocess.TimeoutExpired:
                        now = time.monotonic()
                        # Python sends the rest of it by itself, and refuses it a second time
                        input = None
                    if self.asked:
                        asked_at = asked_at or now
                        by_force = kill_after is not None and now - asked_at >= kill_after
                        _signal(proc, signal.SIGKILL if by_force else signal.SIGTERM)
                    elif timeout is not None and now - started >= timeout:
                        _signal(proc, signal.SIGKILL)
                        stdout, stderr = proc.communicate()
                        raise subprocess.TimeoutExpired(cmd, timeout, stdout, stderr)
            except BaseException:
                _signal(proc, signal.SIGKILL)
                raise


def _signal(proc: subprocess.Popen, number: int) -> None:
    """Send a signal to a command and all it started, when it is still there."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, number)
