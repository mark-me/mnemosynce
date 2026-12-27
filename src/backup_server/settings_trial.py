"""Try the copy of the settings: fetch it from the remote store, and see whether it opens with the
key that is kept here (``settings_copy``).

When it does, the recovery password that was chosen opens it too, as the key was made from that.
What it holds is counted, and nothing in it is used or written down.
"""

import tempfile
from pathlib import Path

from config.version import app_version

from .export_file import ExportError, decrypt, unpack
from .remote import remote, why_not_used
from .restore import rsync_reason, rsync_ssh_command
from .settings_copy import STALL_LIMIT, Kept, NoAnswer, in_store, load, one_at_a_time
from .store_marker import MARKER
from .trial_run import Ended, NothingToTry, TrialRun

# $2 is the name of the copy. The last line says whether it can be fetched
_LOOK = f"""
if [ -f "$1/$2" ]; then
    if [ -r "$1/$2" ]; then echo ready; else echo unread; fi
elif [ -e "$1/{MARKER}" ]; then echo gone
else echo missing
fi
"""


class SettingsTrial(TrialRun):
    """One trial of the copy of the settings, which is of no task. Its status has
    the ``name`` of the file, its ``size``, when it was ``created``, and how many ``tasks``,
    ``keys`` and ``runs`` it holds."""

    task = ""

    def __init__(self, data: Path, dir_remote: str, ssh_config_file: Path | None = None,
                 monthly: bool = False) -> None:
        """
        Args:
            data: The data folder, which has the key.
            dir_remote: ``dir_backup_remote``.
            ssh_config_file: The SSH config of the backups.
            monthly: Whether the monthly check started it, rather than a person.
        """
        super().__init__(monthly)
        self.data = data
        self.dir_remote = dir_remote
        self.ssh_config_file = ssh_config_file

    def _more(self) -> dict:
        return {"name": None, "size": 0, "created": None, "tasks": 0, "keys": 0, "runs": 0}

    def _start_text(self) -> str:
        return "Trying to open the copy of the settings on the remote store"

    def _try(self) -> str:
        nothing = NothingToTry("There is no copy of the settings on the remote store yet, so "
                               "there is nothing to try.")
        if load(self.data) is None:
            raise nothing
        # No new copy, with a new key, comes in between
        with one_at_a_time(self.data, "send"):
            kept = load(self.data)
            if kept is None or kept.made is None or kept.store != self.dir_remote:
                raise nothing
            if kept.replaces:
                raise NothingToTry("The copy of the settings on the remote store still has the "
                                   "recovery password before this one, so there is nothing to "
                                   "try until the next copy.")
            self.status["name"] = kept.name
            blob = self._fetch(kept)
        if blob is None:
            self.status["faults"] = 1
            return ("The copy of the settings is missing on the remote store. The next backup "
                    "sends a new one.")
        self.status["size"] = len(blob)
        return self._open(blob, kept)

    def _open(self, blob: bytes, kept: Kept) -> str:
        """Open the copy and count what it holds."""
        s = self.status
        try:
            holds = unpack(decrypt(blob, kept.key, app_version())).manifest
        except ExportError as exc:
            s["faults"] = 1
            return f"The copy of the settings on the remote store does not open: {exc}"
        s["created"] = holds["created"]
        s["tasks"], s["keys"], s["runs"] = len(holds["tasks"]), len(holds["keys"]), holds["runs"]
        if not s["tasks"]:
            s["faults"] = 1
            return ("The copy of the settings came back and opens, but there is no task in it: "
                    "look at the configuration.")
        return ("The copy of the settings came back and opens: "
                f"{_counted(s['tasks'], 'task')}, {_counted(s['keys'], 'SSH key')} and "
                f"{_counted(s['runs'], 'run')}")

    def _fetch(self, kept: Kept) -> bytes | None:
        """The copy on the remote store; None when it is not there."""
        if reason := why_not_used(self.dir_remote):
            raise Ended(reason)
        there = remote(self.dir_remote)
        folder = there.path if there else self.dir_remote
        ssh = self.ssh_config_file
        try:
            found = in_store(self.dir_remote, _LOOK, [kept.name], ssh, self._stop)
        except NoAnswer as exc:
            raise _cannot_look(str(exc)) from exc
        if found == "gone":
            return None
        if found == "missing":
            raise _cannot_look(f"the file {MARKER} is not there, so its drive may not be mounted")
        if found == "unread":
            raise _cannot_look("the login may not read there")
        with tempfile.TemporaryDirectory() as tmp:
            cmd = ["rsync", f"--timeout={STALL_LIMIT}",
                   *(["-e", rsync_ssh_command(ssh)] if there else []),
                   f"{f'{there.login}:' if there else ''}{folder.rstrip('/')}/{kept.name}",
                   f"{tmp}/"]
            try:
                result = self._stop.run(cmd, text=True, errors="replace")
                self._stop.check()
                if result.returncode:
                    raise _not_fetched(rsync_reason(result.stderr))
                return (Path(tmp) / kept.name).read_bytes()
            except OSError as exc:
                raise _not_fetched(exc.strerror or str(exc)) from exc


def _cannot_look(error: str) -> Ended:
    return Ended(f"Could not look on the remote store: {error}. Nothing was changed.")


def _not_fetched(error: str) -> Ended:
    return Ended(f"The copy of the settings could not be fetched from the remote store: {error}")


def _counted(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"
