"""Put a file or folder of a snapshot back where it came from.

The path in a snapshot stands for the same path in the task's source: the
backup copies ``dir_source/`` into the snapshot folder. A restore copies it
back with ``rsync -a --numeric-ids``, as the backup took it: content, rights
and times, and the owner as far as the login may set it. A source
``user@host:/path`` is written to over SSH, with the same login, key and SSH
settings as the backup; nothing else is needed on that machine.

Two ways to put it back (``Restore.keep``):

- **replace**: the snapshot's files are written over the ones there. Files
  that are not in the snapshot stay: rsync runs without ``--delete``.
- **keep**: the current file or folder is first renamed to
  ``<name>.before-restore-<date>-<time>``, and the snapshot's version takes
  its place, whole.

Before anything is written, a check on the machine of the source
(``CHECK_SCRIPT``, POSIX sh) tells whether the restore can write there; when
it cannot, nothing is changed and the reason is given. A restore that fails
halfway leaves what it wrote, and says at which path it stopped.

The snapshot is only read. The task's ``before_backup`` command does not run.
"""

import logging
import os
import shlex
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .backup_task import SSH_OPTIONS
from .remote import remote, why_not_used

logger = logging.getLogger(__name__)

STEP = "restore"
REPLACE = "replace"
KEEP = "keep"
MODES = (REPLACE, KEEP)
ASIDE = ".before-restore-"

# Tells what is at the target path and whether it can be written: the
# nearest folder that exists on the way to it, as rsync and mkdir -p need to
# write there. -w is false on a file system mounted read-only, too.
CHECK_SCRIPT = r"""
t=$1
a=$(dirname -- "$t")
while [ ! -e "$a" ] && [ ! -L "$a" ]; do a=$(dirname -- "$a"); done
if [ -L "$t" ]; then kind=link
elif [ -d "$t" ]; then kind=dir
elif [ -e "$t" ]; then kind=file
else kind=none
fi
echo "kind=$kind"
echo "folder=$a"
if [ -d "$a" ]; then echo "folder_is_dir=1"; else echo "folder_is_dir=0"; fi
if [ -w "$a" ]; then echo "folder_writable=1"; else echo "folder_writable=0"; fi
if [ "$kind" = dir ] && [ -w "$t" ]; then echo "writable=1"; else echo "writable=0"; fi
"""

# Moves the current version aside (when given a name for it), then makes the
# folders on the way to the target.
PREPARE_SCRIPT = r"""
t=$1
b=$2
p=$3
if [ -n "$b" ] && { [ -e "$t" ] || [ -L "$t" ]; }; then
    if [ -e "$b" ] || [ -L "$b" ]; then
        echo "$b exists already" >&2
        exit 3
    fi
    mv -- "$t" "$b" || exit 1
fi
mkdir -p -- "$p"
"""

Runner = Callable[..., subprocess.CompletedProcess]
Popen = Callable[..., subprocess.Popen]


@dataclass
class Count:
    """The files of a file or folder in a snapshot, and their size.

    ``complete`` is False when counting stopped at its time limit: then
    there are at least that many.
    """
    files: int = 0
    size: int = 0
    complete: bool = True


def count(place: Path, budget: float | None = None) -> Count:
    """Count the regular files of *place* (a file, or a folder and all under
    it) and their size, without following links.

    Args:
        place: A file or folder in a snapshot.
        budget: Stop after this many seconds, with ``complete`` False; None
            counts all.
    """
    result = Count()
    st = place.lstat()
    if not os.path.isdir(place) or os.path.islink(place):
        result.files, result.size = 1, st.st_size
        return result
    deadline = None if budget is None else time.monotonic() + budget
    stack = [str(place)]
    while stack:
        if deadline is not None and time.monotonic() > deadline:
            result.complete = False
            break
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            result.files += 1
                            result.size += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return result


def target_of(dir_source: str, path: str) -> tuple[str | None, str]:
    """Where *path* of a snapshot goes back to: the SSH login (``user@host``,
    or None for a source on this machine) and the path on that machine."""
    if there := remote(dir_source):
        login, base = there.login, there.path
    else:
        login, base = None, dir_source
    return login, f"{base.rstrip('/')}/{path}" if base.rstrip("/") else f"/{path}"


def aside_name(target: str, now: float) -> str:
    """The name the current version gets when it is kept beside the restored one."""
    return f"{target}{ASIDE}{time.strftime('%Y-%m-%d-%H%M%S', time.localtime(now))}"


def rsync_ssh_command(ssh_config_file: Path | None) -> str:
    """The ssh command for rsync's ``-e``, as the backup script makes it.

    rsync splits it on spaces but keeps a quoted part together, without
    understanding backslashes: the config path is quoted with whichever quote
    it does not hold.
    """
    base = "ssh " + " ".join(SSH_OPTIONS)
    if not ssh_config_file:
        return base
    config = str(ssh_config_file)
    if "'" not in config:
        return f"{base} -F '{config}'"
    if '"' not in config:
        return f'{base} -F "{config}"'
    raise ValueError(f"SSH config path contains both ' and \": {config}")


@dataclass
class Restore:
    """One restore: a file or folder of a snapshot back to the task's source.

    Attributes:
        task: The task's name.
        snapshot: The snapshot's name (its date).
        path: The path in the snapshot, relative, never empty.
        place: The file or folder in the snapshot on disk.
        dir_source: The task's ``dir_source``.
        keep: Keep the current version beside the restored one, instead of
            writing over it.
        ssh_config_file: The SSH config of the backups, passed with ``-F``.
        on_progress: Called with the files and bytes dealt with so far, and
            the path rsync is at, as rsync goes.
    """
    task: str
    snapshot: str
    path: str
    place: Path
    dir_source: str
    keep: bool = False
    ssh_config_file: Path | None = None
    on_progress: Callable[[int, int, str], None] | None = None
    runner: Runner = subprocess.run
    popen: Popen = subprocess.Popen
    now: Callable[[], float] = time.time
    status: dict = field(default_factory=dict)

    #: The steps it has, for the progress view, and the one it is at
    steps = (STEP,)
    step = STEP

    def __post_init__(self) -> None:
        self.login, self.target = target_of(self.dir_source, self.path)
        self.is_dir = self.place.is_dir() and not self.place.is_symlink()

    @property
    def where(self) -> str:
        """The machine of the source, for messages."""
        return self.login.rsplit("@", 1)[1] if self.login else "this machine"

    def stop(self) -> bool:
        """Ask it to stop; returns whether it does. It finishes, as the source would be left
        halfway."""
        return False

    def refuse(self, reason: str) -> dict:
        """The status of a restore that does not start, for *reason*; it is
        logged as the restore's result."""
        now = self.now()
        self.status = {"task": self.task, "snapshot": self.snapshot, "path": self.path,
                       "target": self.target, "login": self.login,
                       "mode": KEEP if self.keep else REPLACE, "dt_start": now,
                       "dt_end": now, "success": False, "message": reason, "files": 0,
                       "bytes": 0, "written": 0, "aside": None}
        self._event(reason, "step_end", success=False, level=logging.ERROR)
        return self.status

    def run(self, total: Count | None = None,
            on_count: Callable[[Count], None] | None = None) -> dict:
        """Check, then restore; never raises.

        Args:
            total: The files and size of what is restored, for the progress;
                counted here when not given.
            on_count: Called with that count, before rsync starts.

        Returns:
            The status: ``success``, ``message`` (why it failed, or what it
            did), ``files`` and ``bytes`` dealt with, ``written`` (the files
            that were not the same already), ``aside`` (the name the current
            version got, or None) and ``dt_start``/``dt_end``.
        """
        start = self.now()
        self.status = {"task": self.task, "snapshot": self.snapshot, "path": self.path,
                       "target": self.target, "login": self.login,
                       "mode": KEEP if self.keep else REPLACE, "dt_start": start,
                       "success": False, "message": None, "files": 0, "bytes": 0,
                       "written": 0, "aside": None}
        self._event(f"Restoring '{self.path}' of {self.snapshot} to {self.target} on "
                    f"{self.where}", "step_start")
        try:
            message = self._restore(total, on_count)
        except Exception as exc:  # the run is written down whatever happens
            logger.exception("The restore stopped on an error")
            message = f"The restore stopped on an error: {exc}"
        self.status["dt_end"] = self.now()
        self.status["success"] = message is None
        if message is None:
            message = self._done_text()
            self._event(message, "step_end", success=True)
        elif self.status.get("stopped"):
            self._event(message, "step_end", success=False, stopped=True)
        else:
            self._event(message, "step_end", success=False, level=logging.ERROR)
        self.status["message"] = message
        return self.status

    def _done_text(self) -> str:
        s = self.status
        text = f"Restored {files_text(s['files'])} to {self.target} on {self.where}"
        same = s["files"] - s["written"]
        if same and same == s["files"]:
            text += "; it was the same already" if same == 1 else "; all were the same already"
        elif same:
            text += f"; {same} of them {'was' if same == 1 else 'were'} the same already"
        if s["aside"]:
            text += f"; the current version is now {s['aside']}"
        return text

    # ------------------------------------------------------------------

    def _restore(self, total: Count | None,
                 on_count: Callable[[Count], None] | None) -> str | None:
        """The restore itself; returns why it failed, or None."""
        if reason := why_not_used(self.dir_source):
            return reason
        found, error = self._check()
        if error:
            return error
        if total is None:
            total = count(self.place)
        logger.info("%s, %d bytes, to restore", files_text(total.files), total.size)
        if on_count:
            on_count(total)

        aside = ""
        if self.keep and found["kind"] != "none":
            aside = aside_name(self.target, self.status["dt_start"])
        parent = self.target.rsplit("/", 1)[0] or "/"
        result = self._sh(PREPARE_SCRIPT, self.target, aside, parent)
        if result.returncode != 0:
            return (f"Could not {'move the current version aside or ' if aside else ''}"
                    f"make the folder {parent} on {self.where}: {_last_line(result.stderr)}. "
                    "Nothing was restored.")
        if aside:
            self.status["aside"] = aside
            logger.info("The current version is now %s", aside)
        return self._rsync()

    def _check(self) -> tuple[dict, str | None]:
        """What is at the target, and why the restore cannot write there, if so."""
        result = self._sh(CHECK_SCRIPT, self.target)
        if result.returncode != 0:
            return {}, (f"Could not reach {self.where} to check {self.target}: "
                        f"{_last_line(result.stderr)}. Nothing was changed.")
        found = dict(line.split("=", 1) for line in _text(result.stdout).splitlines()
                     if "=" in line)
        kind, folder = found.get("kind", "none"), found.get("folder", "/")
        if found.get("folder_is_dir") != "1":
            return found, (f"{folder} on {self.where} is a file, where the restore needs a "
                           "folder. Nothing was changed.")
        if found.get("folder_writable") != "1":
            return found, self._cannot_write(folder)
        if not self.keep:
            if kind == "dir" and not self.is_dir:
                return found, (f"{self.target} on {self.where} is a folder, and the snapshot "
                               "has a file there: keep the current version beside it to "
                               "restore it. Nothing was changed.")
            if kind in ("file", "link") and self.is_dir:
                return found, (f"{self.target} on {self.where} is not a folder, and the "
                               "snapshot has a folder there: keep the current version beside "
                               "it to restore it. Nothing was changed.")
        if kind == "dir" and found.get("writable") != "1":
            # Writing in it, or moving it aside, changes the folder itself
            return found, self._cannot_write(self.target)
        return found, None

    def _cannot_write(self, folder: str) -> str:
        if self.login is None and _read_only(folder):
            return (f"{folder} is on a file system mounted read-only, so Mnemosynce cannot "
                    "write there (in Docker, a volume ending in :ro). Nothing was changed.")
        who = self.login.rsplit("@", 1)[0] if self.login else "Mnemosynce"
        return (f"Cannot write to {folder} on {self.where}: the file system is read-only, or "
                f"{who} may not write there. Nothing was changed.")

    def _rsync(self) -> str | None:
        """Copy with rsync, following what it does; returns why it failed, or None."""
        cmd = ["rsync", "-a", "--numeric-ids", "-ii", "--out-format=%i %l %n"]
        dest = self.target + ("/" if self.is_dir else "")
        if self.login:
            cmd += ["-e", rsync_ssh_command(self.ssh_config_file)]
            dest = f"{self.login}:{dest}"
        cmd += [f"{self.place}/" if self.is_dir else str(self.place), dest]
        logger.info("Running rsync to %s", dest)
        last = ""

        def on_item(kind: str, changed: bool, size: int, name: str) -> None:
            nonlocal last
            last = name
            if kind == "f":
                self.status["files"] += 1
                self.status["bytes"] += size
                if changed:
                    self.status["written"] += 1
            if self.on_progress:
                self.on_progress(self.status["files"], self.status["bytes"], name)

        code, stderr = self._follow(cmd, on_item)
        if code == 0:
            return None
        files = self.status["files"]
        at = ""
        if last:
            at = f", at {self.target}/{last.rstrip('/')}" if self.is_dir else f", at {self.target}"
        return (f"rsync stopped with exit code {code} after {files_text(files)}"
                f"{at}: {rsync_reason(stderr)}. What it wrote stays.")

    def _follow(self, cmd: list[str], on_item: Callable[[str, bool, int, str], None],
                **options) -> tuple[int, str]:
        """Run rsync with ``-ii --out-format='%i %l %n'`` and give *on_item* what it deals with
        (``_item()``); returns its exit code and what it said of errors, which is logged too."""
        said: list[str] = []
        with self._start(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         errors="replace", **options) as proc:
            # Read meanwhile: rsync waits when nobody reads its errors
            reader = threading.Thread(target=lambda: said.extend(proc.stderr), daemon=True)
            reader.start()
            for line in proc.stdout:
                if item := _item(line.rstrip("\n")):
                    on_item(*item)
            code = proc.wait()
            reader.join(timeout=5)  # before the with closes what it reads
        stderr = "".join(said)
        for line in stderr.splitlines():
            if line.strip():
                logger.error(line)
        return code, stderr

    def _start(self, cmd: list[str], **options) -> subprocess.Popen:
        return self.popen(cmd, **options)

    def _sh(self, script: str, *args: str) -> subprocess.CompletedProcess:
        """Run *script* with sh on the machine of the source."""
        if self.login:
            cmd = ["ssh"]
            if self.ssh_config_file:
                cmd += ["-F", str(self.ssh_config_file)]
            remote = "sh -s -- " + " ".join(shlex.quote(a) for a in args)
            cmd += [*SSH_OPTIONS, self.login, remote]
        else:
            cmd = ["sh", "-s", "--", *args]
        try:
            return self.runner(cmd, input=script, capture_output=True, text=True,
                               errors="replace")
        except (subprocess.SubprocessError, OSError) as exc:
            return subprocess.CompletedProcess(cmd, 255, "", str(exc))

    def _event(self, message: str, event: str, level: int = logging.INFO, **fields) -> None:
        """Log *message* with a progress event, as ``BackupTask._event`` does."""
        progress = {"event": event, "task": self.task, "step": self.step, **fields}
        logger.log(level, message, extra={"progress": progress})


def files_text(n: int) -> str:
    return f"{n} file{'' if n == 1 else 's'}"


def _item(line: str) -> tuple[str, bool, int, str] | None:
    """A line of rsync's ``-ii --out-format='%i %l %n'``: the kind of the item
    (``f`` a file, ``d`` a folder, ``L`` a link …), whether it was written,
    its size and its name; None for another line."""
    if len(line) < 13 or line[11] != " ":
        return None
    flags, rest = line[:11], line[12:]
    size, _, name = rest.partition(" ")
    if not size.isdigit() or not name:
        return None
    return flags[1], flags[0] != ".", int(size), name


def rsync_reason(stderr: str) -> str:
    """The error rsync gave: its last line that is not its closing summary
    ("rsync error: some files/attrs were not transferred …")."""
    lines = [line.strip() for line in _text(stderr).splitlines() if line.strip()]
    errors = [line for line in lines if not line.startswith("rsync error:")]
    return (errors or lines or ["no reason given"])[-1]


def _read_only(folder: str) -> bool:
    """Whether *folder*, on this machine, is on a file system mounted read-only."""
    try:
        return bool(os.statvfs(folder).f_flag & os.ST_RDONLY)
    except OSError:
        return False


def _last_line(text: str | bytes | None) -> str:
    lines = [line for line in _text(text).splitlines() if line.strip()]
    return lines[-1].strip() if lines else "no reason given"


def _text(output: str | bytes | None) -> str:
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output
