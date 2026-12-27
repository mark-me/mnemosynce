"""Running a command here or over SSH: an ``sh`` script on this machine or another, the options that
every ssh gets, and why a command failed."""

import shlex
import subprocess
from pathlib import Path

from .remote import Remote
from .stop import StopSignal

# Every ssh fails instead of asking for a password nobody types, and gives up
# connecting after this many seconds: a host that is off must not hold the
# backup until the system's TCP timeout. The step scripts use the same.
SSH_CONNECT_TIMEOUT = 10
SSH_OPTIONS = ("-o", "BatchMode=yes", "-o", f"ConnectTimeout={SSH_CONNECT_TIMEOUT}")

# How much of what a command said goes into the reason that a step failed: one
# line, but a path in it can be long
_REASON_LIMIT = 500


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


def as_text(output: str | bytes | None) -> str:
    """Output captured from a process that timed out: bytes, text or nothing."""
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output


def what_went_wrong(result: subprocess.CompletedProcess) -> str:
    """The line of a failed step's stderr that says most: the first error of
    rsync or ssh itself, as those after it often follow from it. Not rsync's
    summary, and not that the connection closed: what was said before that
    tells why, such as a login that was refused."""
    lines = [line.strip() for line in as_text(result.stderr).splitlines() if line.strip()]
    for line in lines:
        if line.startswith(("rsync: ", "ssh: ")) and "connection unexpectedly closed" not in line:
            return line[:_REASON_LIMIT]
    said = [line for line in lines if not line.startswith("rsync")]
    return (said or lines or [f"exit code {result.returncode}"])[-1][:_REASON_LIMIT]
