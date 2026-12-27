"""Try a restore: fetch a few files of a task from the remote store, and see whether they are the
same as in the snapshot here.

A check (``check``) says that the copies are the same. A trial says that you get them back. It
takes the newest snapshot that is whole in both stores, and picks files from the one here, anew
each time: a file that is gone from the remote store is found that way too. They are fetched as a
restore does (``remote_restore``), also from a store that is a folder on this server, and compared
by content.

Nothing is written but what is fetched, in a folder of its own that is removed afterwards. A
trial does not know the source of the task. What a restart left behind goes as with a restore.
"""

import logging
import os
import random
import stat
import time
from collections.abc import Callable
from pathlib import Path

from .backup_task import hold_task_lock
from .check import DIFFERENT, MISSING, size_text, synced
from .remote import remote, why_not_used
from .remote_restore import FETCHED, STALL_LIMIT, fetch_in, remove_fetched, room_free, room_needed
from .remote_snapshots import CannotLook, present, snapshots
from .restore import Count, files_text, rsync_reason, rsync_ssh_command
from .snapshot_entries import NotInSnapshot
from .stop import Stopped, StopSignal

logger = logging.getLogger(__name__)

STEP = "trial"
#: What a trial fetches of a task, at most
MAX_FILES = 20
MAX_BYTES = 100_000_000
#: How many files are picked at random first, to have enough that fit together
_POOL = 500
#: Next to ``check.MISSING`` and ``check.DIFFERENT``: it is there, and did not come back
UNREADABLE = "unreadable"

STOPPED_TRIAL = "The trial was stopped."

# rsync's exit codes that mean it fetched what it could: with 23 some files did not come
_RSYNC_DONE = (0, 23, 24)
_BLOCK = 1024 * 1024


class _Ended(Exception):
    """The trial ends here; the text says why."""


class _NothingToTry(_Ended):
    """There is nothing to try, which is no failure."""


class Trial:
    """One trial of a task. ``run()`` never raises; ``stop()`` ends it, from another thread."""

    def __init__(self, task: str, store: Path, dir_remote: str, data: Path,
                 ssh_config_file: Path | None = None, monthly: bool = False,
                 pick: random.Random | None = None, now: Callable[[], float] = time.time) -> None:
        """
        Args:
            task: The name of the task.
            store: The local store.
            dir_remote: ``dir_backup_remote``.
            data: The data folder, to fetch to when the local store cannot be written in.
            ssh_config_file: The SSH config of the backups.
            monthly: Whether the monthly check started it, rather than a person.
            pick: What picks the files.
        """
        self.task = task
        self.task_dir = store / task
        self.dir_remote = dir_remote
        self.folder = fetch_in(store, task, data)
        self.ssh_config_file = ssh_config_file
        self.monthly = monthly
        self.now = now
        self.status: dict = {}
        self._pick = pick or random.SystemRandom()
        self._stop = StopSignal()

    def stop(self) -> None:
        """Ask it to stop. It has changed nothing, so that is safe at any moment."""
        self._stop.stop()

    def run(self) -> dict:
        """Try it, while no backup of the task runs.

        Returns:
            The status: ``success`` (no fault was found), ``completed`` (everything was tried),
            ``stopped``, ``nothing`` (there was nothing to try), ``snapshot``, ``paths`` (the
            files that were tried), ``files`` and ``bytes`` that came back, ``faults`` (how
            many), ``differences`` (``{"path", "kind"}`` for each), ``message`` and
            ``dt_start``/``dt_end``.
        """
        s = self.status = {
            "task": self.task, "snapshot": None, "monthly": self.monthly,
            "dt_start": self.now(), "dt_end": None, "success": False, "completed": False,
            "stopped": False, "nothing": False, "paths": [], "files": 0, "bytes": 0,
            "faults": 0, "differences": [], "message": None}
        self._event(f"Trying to restore files of {self.task} from the remote store", "step_start")
        try:
            with hold_task_lock(self.task_dir) as locked:
                if not locked:
                    raise _Ended(f"A run of task '{self.task}' is going, from the command line: "
                                 "nothing was tried. Try again when it has finished.")
                self._try()
            s["completed"] = True
            s["message"] = self._done_text()
        except Stopped:
            s["stopped"] = True
            s["message"] = STOPPED_TRIAL
        except _NothingToTry as exc:
            s["completed"] = s["nothing"] = True
            s["message"] = str(exc)
        except _Ended as exc:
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

    # ------------------------------------------------------------------

    def _try(self) -> None:
        if reason := why_not_used(self.dir_remote):
            raise _Ended(reason)
        snapshot = self.status["snapshot"] = self._newest()
        chosen = self._choose(self.task_dir / snapshot)
        self.status["paths"] = [os.fsencode(path).decode("utf-8", "replace") for path in chosen]
        try:
            self._make_room(chosen)
            self._fetch(snapshot, list(chosen))
            self._compare(snapshot, list(chosen))
        finally:
            self._tidy()

    def _newest(self) -> str:
        """The newest snapshot on the remote store that the sync sent from here as it is now."""
        try:
            there = snapshots(self.dir_remote, self.task, self.ssh_config_file, self._stop).names
        except (CannotLook, PermissionError) as exc:
            raise self._cannot_look(exc) from exc
        if not there:
            raise _NothingToTry(f"There is no snapshot of {self.task} on the remote store yet, so "
                                "there is nothing to try.")
        sent = synced(self.task_dir, self.dir_remote, self.task)
        for name in there:
            if name in sent and (self.task_dir / name).is_dir():
                return name
        raise _NothingToTry(f"No snapshot of {self.task} is whole in both stores yet, so there is "
                            "nothing to compare with.")

    def _choose(self, snapshot: Path) -> dict[str, int]:
        """The files to fetch, each with its size: picked at random, passing over what does not
        fit with those before it."""
        pool: list[tuple[str, int]] = []
        seen = 0
        for path, size in self._files(snapshot):
            if size > MAX_BYTES:
                continue
            seen += 1
            if len(pool) < _POOL:
                pool.append((path, size))
            elif (at := self._pick.randrange(seen)) < _POOL:  # each has the same chance
                pool[at] = (path, size)
        self._pick.shuffle(pool)
        chosen: dict[str, int] = {}
        room = MAX_BYTES
        for path, size in pool:
            if size <= room:
                chosen[path] = size
                room -= size
            if len(chosen) == MAX_FILES:
                break
        if not chosen:
            raise _NothingToTry(f"Snapshot {snapshot.name} has no file of at most "
                                f"{size_text(MAX_BYTES)}, so there is nothing to try.")
        return chosen

    def _files(self, snapshot: Path):
        """Each regular file of the snapshot, by its path in it, with its size."""
        folders = [""]
        while folders:
            self._stop.check()
            folder = folders.pop()
            try:
                with os.scandir(snapshot / folder) as entries:
                    for entry in entries:
                        path = f"{folder}/{entry.name}" if folder else entry.name
                        if entry.is_dir(follow_symlinks=False):
                            folders.append(path)
                        elif entry.is_file(follow_symlinks=False):
                            yield path, entry.stat(follow_symlinks=False).st_size
            except OSError as exc:
                logger.warning("Cannot look in %s: %s", folder or snapshot, exc.strerror)

    def _make_room(self, chosen: dict[str, int]) -> None:
        """An empty folder to fetch to, when there is room for it."""
        try:
            remove_fetched(self.folder)
            needed = room_needed(Count(len(chosen), sum(chosen.values())))
            if needed > (free := room_free(self.folder)):
                raise _Ended(f"There is too little room in {self.folder} to fetch it from the "
                             f"remote store: it needs {size_text(needed)}, and {size_text(free)} "
                             "is free. Nothing was changed.")
            (self.folder / FETCHED).mkdir(mode=0o700)
        except OSError as exc:
            raise _Ended(f"Could not make a folder in {self.folder} to fetch to: "
                         f"{exc.strerror or exc}. Nothing was changed.") from exc

    def _fetch(self, snapshot: str, paths: list[str]) -> None:
        """Fetch the files. What does not come is for ``_compare()``."""
        there = remote(self.dir_remote)
        folder = f"{there.login}:{there.path}" if there else self.dir_remote
        # The paths go in a list, as rsync would read a * in an argument as a pattern
        cmd = ["rsync", "-a", "--numeric-ids", "--chmod=u+rwX", f"--timeout={STALL_LIMIT}",
               "--files-from=-", "--from0", "--no-implied-dirs",
               *(["-e", rsync_ssh_command(self.ssh_config_file)] if there else []),
               f"{folder.rstrip('/')}/{self.task}/{snapshot}/", f"{self.folder / FETCHED}/"]
        logger.info("Fetching %s from %s", files_text(len(paths)), cmd[-2])
        names = b"".join(b"./" + os.fsencode(path) + b"\0" for path in paths)
        try:
            result = self._stop.run(cmd, input=names)
        except OSError as exc:
            raise _Ended(f"Could not look on the remote store: {exc.strerror or exc}. "
                         "Nothing was changed.") from exc
        self._stop.check()
        said = result.stderr.decode("utf-8", "replace")
        for line in filter(None, said.splitlines()):
            logger.warning(line)
        if result.returncode not in _RSYNC_DONE:
            came = sum(1 for path in paths if os.path.lexists(self.folder / FETCHED / path))
            raise _Ended(f"Fetching from the remote store stopped with exit code "
                         f"{result.returncode} after {files_text(came)}: {rsync_reason(said)}. "
                         "Nothing was changed.")

    def _compare(self, snapshot: str, paths: list[str]) -> None:
        """Compare each file with the one here, and find out why one did not come."""
        s = self.status
        found: dict[str, str] = {}
        gone = []
        for path in paths:
            self._stop.check()
            back = self.folder / FETCHED / path
            if not os.path.lexists(back):
                gone.append(path)
                continue
            try:
                same = self._same(self.task_dir / snapshot / path, back)
            except OSError as exc:
                logger.warning("Cannot read %s: %s", path, exc.strerror)
                found[path] = UNREADABLE
                continue
            s["files"] += 1
            s["bytes"] += back.lstat().st_size
            if not same:
                found[path] = DIFFERENT
        if gone:
            try:
                there = present(self.dir_remote, self.task, snapshot, gone, self.ssh_config_file,
                                self._stop)
            except NotInSnapshot:
                there = set()
            except (CannotLook, PermissionError) as exc:
                raise self._cannot_look(exc) from exc
            found |= {path: UNREADABLE if at in there else MISSING
                      for at, path in enumerate(gone)}
        s["faults"] = len(found)
        s["differences"] = [
            {"path": os.fsencode(path).decode("utf-8", "replace"), "kind": found[path]}
            for path in sorted(found)]

    def _same(self, here: Path, back: Path) -> bool:
        """Whether two files hold the same. What came back can be something else than a file."""
        if not stat.S_ISREG(back.lstat().st_mode):
            return False
        if here.stat().st_size != back.stat().st_size:
            return False
        with open(here, "rb") as one, open(back, "rb") as other:
            while block := one.read(_BLOCK):
                self._stop.check()
                if block != other.read(_BLOCK):
                    return False
        return True

    def _done_text(self) -> str:
        s = self.status
        if not s["faults"]:
            return (f"{files_text(s['files'])} came back from snapshot {s['snapshot']}, "
                    f"{'the same as here' if s['files'] == 1 else 'all the same as here'}")
        kinds = [d["kind"] for d in s["differences"]]
        words = ", ".join(f"{kinds.count(kind)} {kind}" for kind in dict.fromkeys(kinds))
        total = f"{s['faults']} difference{'' if s['faults'] == 1 else 's'}"
        return f"Tried {files_text(len(s['paths']))} of snapshot {s['snapshot']}: {total}: {words}"

    @staticmethod
    def _cannot_look(exc: Exception) -> _Ended:
        why = "the login may not read there" if isinstance(exc, PermissionError) else exc
        return _Ended(f"Could not look on the remote store: {why}. Nothing was changed.")

    def _tidy(self) -> None:
        try:
            remove_fetched(self.folder)
        except OSError as exc:
            logger.warning("Could not remove what was fetched, in %s: %s", self.folder, exc)

    def _event(self, message: str, event: str, level: int = logging.INFO, **fields) -> None:
        """Log *message* with a progress event, as ``BackupTask._event`` does."""
        progress = {"event": event, "task": self.task, "step": STEP, **fields}
        logger.log(level, message, extra={"progress": progress})
