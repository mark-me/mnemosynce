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
    if there:
        config = ["-F", str(ssh_config)] if ssh_config else []
        # The shell of the login gets one text, and takes it apart again
        cmd = ["ssh", *config, *SSH_OPTIONS, there.login,
               f"sh -s -- {' '.join(map(shlex.quote, args))}"]
    else:
        cmd = ["sh", "-s", "--", *args]
    return stop.run(cmd, input=script, text=True, errors="surrogateescape", timeout=timeout)
