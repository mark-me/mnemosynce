"""Run an ``sh`` script on this machine or another, the same way on both."""

import shlex
import subprocess
from pathlib import Path

from .backup_task import SSH_OPTIONS
from .remote import Remote
from .stop import StopSignal


def run_script(there: Remote | None, script: str, args: list[str], ssh_config: Path | None,
               stop: StopSignal, timeout: float) -> subprocess.CompletedProcess:
    """Give *script* to ``sh`` on the machine *there*, or on this one for None, with *args* as
    ``$1`` and further. The output is text, in which what is no UTF-8 can be written back.

    Raises:
        subprocess.TimeoutExpired: It took longer than *timeout*, and was ended.
        OSError: It could not be started.
    """
    return stop.run(command(there, args, ssh_config), input=script, text=True,
                    errors="surrogateescape", timeout=timeout)


def command(there: Remote | None, args: list[str], ssh_config: Path | None) -> list[str]:
    """The command that runs the script on its input, as ``run_script()`` does."""
    if not there:
        return ["sh", "-s", "--", *args]
    config = ["-F", str(ssh_config)] if ssh_config else []
    # The shell of the login gets one text, and takes it apart again
    return ["ssh", *config, *SSH_OPTIONS, there.login,
            f"sh -s -- {' '.join(map(shlex.quote, args))}"]
