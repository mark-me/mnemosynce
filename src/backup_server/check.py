"""Check a snapshot: read every file again and compare it with another copy.

A successful run says a backup was written, not that it can be read back. A
check reads every file of a snapshot and of another copy, and compares their
checksums with rsync (``--checksum --dry-run``): each side reads its own
files, only checksums travel, and nothing is written on either side.

- **Against the remote store** (``REMOTE``): the same snapshot on the remote
  store, which the sync made. Every difference is a fault: a file missing
  there, extra there, or with other content. A snapshot the sync has not
  sent completely yet is not checked.
- **Against the source** (``SOURCE``): the snapshot against the source as it
  is now, with the task's excludes. A file changed since the backup differs,
  as it should. A file whose size and modification time are those of the
  snapshot but whose content differs did not change through a program, which
  updates the time: one of the copies is **damaged**, and that is a fault.
  The others are changed, added or removed since the backup.

Rights, owners and times alone are not compared: only content, and whether a
file, link or device is there.
"""

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .remote import remote, why_not_used
from .restore import Count, _last_line, _text, count, rsync_ssh_command

logger = logging.getLogger(__name__)

STEP = "check"
REMOTE = "remote"
SOURCE = "source"
AGAINST = (REMOTE, SOURCE)

# What a difference is. Against the remote store every kind is a fault;
# against the source only DAMAGED is.
MISSING = "missing"      # in the snapshot, not on the remote store
EXTRA = "extra"          # on the remote store, not in the snapshot
DIFFERENT = "different"  # other content on the remote store
DAMAGED = "damaged"      # same size and time as the source, other content
CHANGED = "changed"      # changed in the source since the backup
ADDED = "added"          # in the source, not in the snapshot
REMOVED = "removed"      # in the snapshot, no longer in the source
UNREADABLE = "unreadable"  # it is there, and did not come back: only a trial (``trial``) has it
FAULTS = {REMOTE: (MISSING, EXTRA, DIFFERENT), SOURCE: (DAMAGED,)}

# How many differences are kept by path, faults first; the rest are counted
MAX_LISTED = 1000

# The file in a task's folder that lists the snapshots the sync sent
# completely, after a first line naming the destination (sync_backup_to_remote.sh)
SYNCED_LIST = "synced_remote.lst"

# rsync's exit codes that still mean it compared what it could read: 24 is a
# file that vanished from the source while it was read
_RSYNC_DONE = (0, 24)

Popen = Callable[..., subprocess.Popen]


def remote_task_dir(dir_remote: str, task: str) -> str:
    """The task's folder on the remote store, as the sync writes it."""
    return f"{dir_remote.rstrip('/')}/{task}"


def synced(task_dir: Path, dir_remote: str, task: str) -> set[str]:
    """The snapshots the sync sent completely to the remote store of now:
    none when the list was written for another destination."""
    try:
        lines = (task_dir / SYNCED_LIST).read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    if not lines or lines[0] != f"# destination: {remote_task_dir(dir_remote, task)}":
        return set()
    return {line.strip() for line in lines[1:] if line.strip()}


@dataclass
class Check:
    """One check of a snapshot, against the remote store or the source.

    Attributes:
        task: The task's name.
        snapshot: The snapshot's name (its date).
        against: ``REMOTE`` or ``SOURCE``.
        task_dir: The task's folder in the local store.
        dir_source: The task's ``dir_source``.
        dir_remote: The configuration's ``dir_backup_remote``.
        ssh_config_file: The SSH config of the backups, passed with ``-F``.
        on_progress: Called with the files and bytes read so far, and the
            path rsync is at.
        monthly: Whether the monthly check started it, rather than a person.
    """
    task: str
    snapshot: str
    against: str
    task_dir: Path
    dir_source: str
    dir_remote: str
    ssh_config_file: Path | None = None
    on_progress: Callable[[int, int, str], None] | None = None
    monthly: bool = False
    popen: Popen = subprocess.Popen
    now: Callable[[], float] = time.time
    status: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.against not in AGAINST:
            raise ValueError(f"A check is against {' or '.join(AGAINST)}, not {self.against!r}")
        self.place = self.task_dir / self.snapshot
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._proc_lock = threading.Lock()

    @property
    def other(self) -> str:
        """The other copy, for messages: the remote store or the source."""
        return "the remote store" if self.against == REMOTE else "the source"

    def stop(self) -> None:
        """Stop the check: rsync ends, and the check is stored as stopped.
        Nothing is written either way, so stopping is safe at any moment."""
        self._stop.set()
        with self._proc_lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.terminate()

    def refuse(self, reason: str) -> dict:
        """The status of a check that does not start, for *reason*."""
        now = self.now()
        self.status = self._new_status(now)
        self.status.update(dt_end=now, message=reason)
        self._event(reason, "step_end", success=False, level=logging.ERROR)
        return self.status

    def run(self, total: Count | None = None,
            on_count: Callable[[Count], None] | None = None) -> dict:
        """Check the snapshot; never raises.

        Args:
            total: The files and size of the snapshot, for the progress;
                counted here when not given.
            on_count: Called with that count, before rsync starts.

        Returns:
            The status: ``success`` (it compared everything and found no
            fault), ``completed``, ``stopped``, ``files`` and ``bytes`` read,
            ``faults`` and ``changed`` (the differences that are not
            faults), ``differences`` (``{"path", "kind"}``, faults first, at
            most ``MAX_LISTED``), ``more`` (the differences not listed),
            ``message`` and ``dt_start``/``dt_end``.
        """
        start = self.now()
        self.status = self._new_status(start)
        self._event(f"Checking snapshot {self.snapshot} of {self.task} against {self.other}",
                    "step_start")
        try:
            message = self._check(total, on_count)
        except Exception as exc:  # the check is written down whatever happens
            logger.exception("The check stopped on an error")
            message = f"The check stopped on an error: {exc}"
        s = self.status
        s["dt_end"] = self.now()
        s["message"] = message or self._done_text()
        s["success"] = s["completed"] and not s["faults"]
        # A stop is no failure, unless a fault was found by then
        stopped = s["stopped"] and not s["faults"]
        level = logging.INFO if s["success"] or stopped else logging.ERROR
        self._event(s["message"], "step_end", success=s["success"], stopped=stopped, level=level)
        return s

    # ------------------------------------------------------------------

    def _new_status(self, start: float) -> dict:
        return {"task": self.task, "snapshot": self.snapshot, "against": self.against,
                "monthly": self.monthly, "dt_start": start, "dt_end": None,
                "success": False, "completed": False, "stopped": False, "files": 0,
                "bytes": 0, "faults": 0, "changed": 0, "differences": [], "more": 0,
                "message": None}

    def _check(self, total: Count | None,
               on_count: Callable[[Count], None] | None) -> str | None:
        """The check itself; returns why it did not complete, or None."""
        if reason := why_not_used(
                self.dir_remote if self.against == REMOTE else self.dir_source):
            return reason
        if not self.place.is_dir():
            return f"Snapshot {self.snapshot} of {self.task} is not in the local store."
        if self.against == REMOTE and self.snapshot not in synced(
                self.task_dir, self.dir_remote, self.task):
            return (f"Snapshot {self.snapshot} was not sent to the remote store completely "
                    "yet, so it was not checked: a sync that succeeds sends it.")
        if total is None:
            total = count(self.place)
        logger.info("%d files, %d bytes, to check", total.files, total.size)
        if on_count:
            on_count(total)
        return self._rsync()

    def _command(self) -> list[str]:
        """rsync, comparing checksums without writing anything (``--dry-run``):
        from the snapshot to the remote store, or from the source to the
        snapshot, so the snapshot is never what rsync would change."""
        cmd = ["rsync", "-rlDt", "--checksum", "--dry-run", "--delete", "-ii",
               "--out-format=%i %l %n"]
        if self.against == REMOTE:
            sender = f"{self.place}/"
            receiver = f"{remote_task_dir(self.dir_remote, self.task)}/{self.snapshot}/"
            there = remote(self.dir_remote)
        else:
            excludes = self.task_dir / "excludes.lst"
            if excludes.is_file():
                cmd.append(f"--exclude-from={excludes}")
            sender = f"{self.dir_source.rstrip('/')}/"
            receiver = f"{self.place}/"
            there = remote(self.dir_source)
        if there:
            cmd += ["-e", rsync_ssh_command(self.ssh_config_file)]
        return [*cmd, sender, receiver]

    def _rsync(self) -> str | None:
        """Run rsync and sort what it reports; returns why it did not
        complete, or None."""
        cmd = self._command()
        logger.info("Running %s", " ".join(cmd[:-2] + [f"'{cmd[-2]}'", f"'{cmd[-1]}'"]))
        found: list[dict] = []
        s = self.status
        stderr_lines: list[str] = []
        with self._proc_lock:
            if self._stop.is_set():
                s["stopped"] = True
                return "The check was stopped before it started."
            self._proc = self.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, errors="replace")
        proc = self._proc
        reader = threading.Thread(target=lambda: stderr_lines.extend(proc.stderr), daemon=True)
        reader.start()
        with proc:
            for line in proc.stdout:
                item = _item(line.rstrip("\n"))
                if item is None:
                    continue
                flags, size, name = item
                if flags[1] == "f" and not flags.startswith("*"):
                    s["files"] += 1
                    s["bytes"] += size
                if kind := self._kind(flags, name):
                    found.append({"path": name, "kind": kind})
                if self.on_progress:
                    self.on_progress(s["files"], s["bytes"], name)
            code = proc.wait()
            reader.join(timeout=5)  # before the with closes what it reads
        with self._proc_lock:
            self._proc = None
        self._sort(found)
        stderr = "".join(stderr_lines)
        if self._stop.is_set():
            s["stopped"] = True
            return (f"The check was stopped after {_files(s['files'])}; "
                    f"{self._found_text() or 'no difference found so far'}.")
        for line in stderr.splitlines():
            if line.strip():
                logger.warning(line)
        if code not in _RSYNC_DONE:
            return (f"rsync stopped with exit code {code} after {_files(s['files'])}: "
                    f"{_reason(stderr)}. "
                    f"{self._found_text().capitalize() or 'No difference found so far'}.")
        s["completed"] = True
        return None

    def _kind(self, flags: str, name: str) -> str | None:
        """What a line of rsync's itemized output says about one item, or
        None when it is the same on both sides, or a folder."""
        remote = self.against == REMOTE
        if flags.startswith("*deleting"):
            if name.endswith("/"):
                return None
            # On the receiving side only: the remote store, or the snapshot
            return EXTRA if remote else REMOVED
        if flags[1] == "d" or flags[0] not in "><c":
            return None  # a folder, or the same content (rights or times alone)
        if "+++" in flags:
            return MISSING if remote else ADDED
        if flags[2] != "c":
            return None
        if remote:
            return DIFFERENT
        # The same size and time with other content: no program wrote it
        same_size_and_time = flags[1] == "f" and flags[3] != "s" and flags[4] not in "tT"
        return DAMAGED if same_size_and_time else CHANGED

    def _sort(self, found: list[dict]) -> None:
        """Count the differences, and keep the first ``MAX_LISTED`` by path,
        faults first."""
        faults = FAULTS[self.against]
        s = self.status
        s["faults"] = sum(1 for d in found if d["kind"] in faults)
        s["changed"] = len(found) - s["faults"]
        found.sort(key=lambda d: (d["kind"] not in faults, d["path"]))
        s["differences"] = found[:MAX_LISTED]
        s["more"] = max(0, len(found) - MAX_LISTED)

    def _found_text(self) -> str:
        """The differences found, in words, or an empty string for none."""
        s = self.status
        counts: dict[str, int] = {}
        for d in s["differences"]:
            counts[d["kind"]] = counts.get(d["kind"], 0) + 1
        if not counts:
            return ""
        words = ", ".join(f"{n} {kind}" for kind, n in counts.items())
        total = s["faults"] + s["changed"]
        more = f" (the first {MAX_LISTED} listed)" if s["more"] else ""
        return f"{total} difference{'' if total == 1 else 's'}: {words}{more}"

    def _done_text(self) -> str:
        s = self.status
        read = f"{_files(s['files'])}, {size_text(s['bytes'])}"
        if self.against == REMOTE:
            if not s["faults"]:
                return f"The same as on the remote store: {read} read on both sides"
            return f"{self._found_text().capitalize()} with the remote store; {read} read"
        if not s["faults"] and not s["changed"]:
            return f"The same as the source: {read} read on both sides"
        damaged = (f"{s['faults']} damaged file{'' if s['faults'] == 1 else 's'}"
                   if s["faults"] else "no damaged file")
        changed = (f"; {s['changed']} changed, added or removed since the backup"
                   if s["changed"] else "")
        return f"Against the source: {damaged}{changed}; {read} read"

    def _event(self, message: str, event: str, level: int = logging.INFO, **fields) -> None:
        """Log *message* with a progress event, as ``BackupTask._event`` does."""
        progress = {"event": event, "task": self.task, "step": STEP, **fields}
        logger.log(level, message, extra={"progress": progress})


def _item(line: str) -> tuple[str, int, str] | None:
    """A line of rsync's ``-ii --out-format='%i %l %n'``: its 11 flags, the
    size and the name; None for another line."""
    if len(line) < 13 or line[11] != " ":
        return None
    flags, rest = line[:11], line[12:]
    size, _, name = rest.lstrip().partition(" ")
    if not size.isdigit() or not name:
        return None
    return flags, int(size), name


def _reason(stderr: str) -> str:
    lines = [line.strip() for line in _text(stderr).splitlines() if line.strip()]
    errors = [line for line in lines if not line.startswith("rsync error:")]
    return (errors or lines or [_last_line("")])[-1]


def _files(n: int) -> str:
    return f"{n:,} file{'' if n == 1 else 's'}"


def size_text(n: int) -> str:
    for unit in ("bytes", "kB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:,} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} TB"
