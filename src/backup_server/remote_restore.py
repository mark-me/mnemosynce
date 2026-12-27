"""Put a file or folder of a snapshot on the remote store back where it came from.

rsync does not copy from one machine to another, so there are two steps. First everything is
fetched to a folder of its own on this server, and only when all of it is there, ``Restore`` puts
it back at the source as it does from the local store. Whatever goes wrong while fetching, the
source is as it was. That is also why a restore can be stopped until then, and not after.

What is fetched goes to ``FETCHED`` in a folder that the caller chooses (``fetch_in()``). Its name
starts as that of a backup being written, so in a task's folder the next backup removes what a
restart left behind, and the sync does not send it. A store that is a folder on this server needs
none of this: it is put back from there.
"""

import logging
import os
import shutil
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from .check import size_text
from .remote import remote, why_not_used
from .remote_snapshots import CannotLook, measure
from .restore import Count, Restore, files_text, rsync_reason, rsync_ssh_command
from .snapshot_entries import NotInSnapshot
from .stop import Stopped, StopSignal

logger = logging.getLogger(__name__)

#: The folder that is fetched to, in the one the caller gives
FETCHED = ".in-progress-restore"
#: The steps, as ``on_step`` gets them
FETCH = "fetch"
PUT_BACK = "put back"
#: How many seconds the remote store may take to count a folder: there may be millions of files
COUNT_LIMIT = 3600
#: How many seconds nothing may come while fetching, such as from a machine that went off
STALL_LIMIT = 120
#: What a file takes on the disk besides its contents, at most: the rest of its last block
_PER_FILE = 4096

_STOPPED = ("The restore was stopped before everything was fetched from the remote store. "
            "Nothing was changed.")


def fetch_in(store: Path | None, task: str, data: Path) -> Path:
    """The folder to fetch to: that of the task in the local store, which has the most room, or
    *data* when the store cannot be used.

    Args:
        store: The local store; None when its drive is not mounted, or there is none.
        data: The data folder of Mnemosynce.
    """
    if store and store.is_dir():
        folder = store / task
        if os.access(folder if folder.is_dir() else store, os.W_OK | os.X_OK):
            return folder
    return data


def room_needed(total: Count) -> int:
    """How many bytes fetching *total* takes on the disk, at most."""
    return total.size + total.files * _PER_FILE


def room_free(folder: Path) -> int:
    """How many bytes can still be written in *folder*, which may not be there yet."""
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    found = os.statvfs(folder)
    return found.f_bavail * found.f_frsize


def remove_fetched(folder: Path) -> None:
    """Remove what a restore fetched to *folder*, or left there when it was interrupted.

    Raises:
        OSError: It could not be removed.
    """
    fetched = folder / FETCHED
    if not os.path.lexists(fetched):
        return
    shutil.rmtree(fetched, ignore_errors=True)
    if fetched.exists():
        # A folder that may not be written in keeps its files, unless root removes them
        fetched.chmod(0o700)
        for place, names, _files in os.walk(fetched):
            for name in names:
                inner = os.path.join(place, name)
                if not os.path.islink(inner):
                    os.chmod(inner, 0o700)
        shutil.rmtree(fetched)


class RemoteRestore(Restore):
    """One restore from the remote store. ``run()`` and ``refuse()`` are those of ``Restore``;
    the status has ``stopped`` too, whether it was stopped before anything changed."""

    def __init__(self, store: str, folder: Path,
                 on_step: Callable[[str], None] | None = None, **restore) -> None:
        """
        Args:
            store: ``dir_backup_remote``.
            folder: Where to fetch to (``fetch_in()``).
            on_step: Called with ``FETCH`` and ``PUT_BACK`` as each starts. ``on_count`` and
                ``on_progress`` are then called for that step, from the start.
            restore: What ``Restore`` takes, but for ``place``, which follows from the rest.
        """
        super().__init__(place=folder / FETCHED / restore["path"], **restore)
        self.store = store
        self.folder = folder
        self.on_step = on_step
        self._stop = StopSignal()
        self._lock = threading.Lock()
        self._proc = None
        self._can_stop = True

    def stop(self) -> bool:
        """Stop the restore, unless it is putting back: then it finishes.

        Returns:
            Whether it stops.
        """
        with self._lock:
            if not self._can_stop:
                return False
            self._stop.stop()
            if self._proc is not None and self._proc.poll() is None:
                self._proc.terminate()
            return True

    def measure(self, timeout: float) -> Count:
        """How much there is to restore, as the remote store says.

        Raises:
            NotInSnapshot, PermissionError, CannotLook, Stopped: As ``remote_snapshots.measure()``.
        """
        kind, total = measure(self.store, self.task, self.snapshot, self.path,
                              self.ssh_config_file, self._stop, timeout)
        self.is_dir = kind == "dir"
        return total

    # ------------------------------------------------------------------

    def _restore(self, total: Count | None,
                 on_count: Callable[[Count], None] | None) -> str | None:
        self.status["stopped"] = False
        try:
            return self._fetch_and_put_back(on_count)
        except Stopped:
            self.status["stopped"] = True
            return _STOPPED

    def _fetch_and_put_back(self, on_count: Callable[[Count], None] | None) -> str | None:
        """Both steps; returns why it failed, or None."""
        if reason := why_not_used(self.store) or why_not_used(self.dir_source):
            return reason
        self._step(FETCH)
        try:
            total = self.measure(COUNT_LIMIT)
        except NotInSnapshot:
            return self._not_there()
        except PermissionError:
            return (f"The remote store does not let Mnemosynce read all of {self.path}. "
                    "Nothing was changed.")
        except CannotLook as exc:
            return f"Could not look on the remote store: {exc}. Nothing was changed."
        if not remote(self.store):
            self.place = Path(self.store, self.task, self.snapshot, self.path)
            return self._put_back(total, on_count)

        # Before everything is fetched for nothing
        _found, error = self._check()
        if error:
            return error
        made = False
        try:
            try:
                remove_fetched(self.folder)
                needed, free = room_needed(total), room_free(self.folder)
                if needed > free:
                    return (f"There is too little room in {self.folder} to fetch it from the "
                            f"remote store: it needs {size_text(needed)}, and {size_text(free)} "
                            "is free. Nothing was changed.")
                if not self.folder.exists():
                    self.folder.mkdir()
                    made = True
                (self.folder / FETCHED).mkdir(mode=0o700)
            except OSError as exc:
                return (f"Could not make a folder in {self.folder} to fetch to: "
                        f"{exc.strerror or exc}. Nothing was changed.")
            if on_count:
                on_count(total)
            return self._fetch() or self._put_back(total, on_count)
        finally:
            self._tidy(made)

    def _step(self, step: str) -> None:
        self._stop.check()
        if self.on_step:
            self.on_step(step)

    def _put_back(self, total: Count, on_count: Callable[[Count], None] | None) -> str | None:
        with self._lock:
            self._stop.check()
            self._can_stop = False
        self._step(PUT_BACK)
        return super()._restore(total, on_count)

    def _fetch(self) -> str | None:
        """Fetch everything; returns why it failed, or None."""
        there = remote(self.store)
        # The path goes in a list, as rsync would read a * in an argument as a pattern
        cmd = ["rsync", "-a", "--numeric-ids", "-ii", "--out-format=%i %l %n",
               f"--timeout={STALL_LIMIT}", "-r", "--files-from=-", "--from0",
               "--no-implied-dirs", "-e", rsync_ssh_command(self.ssh_config_file),
               f"{there.login}:{there.path.rstrip('/')}/{self.task}/{self.snapshot}/",
               f"{self.folder / FETCHED}/"]
        logger.info("Fetching from %s", cmd[-2])
        done = Count()

        def on_item(kind: str, _changed: bool, size: int, name: str) -> None:
            if kind == "f":
                done.files += 1
                done.size += size
            if self.on_progress:
                self.on_progress(done.files, done.size, name)

        with tempfile.TemporaryFile() as names:
            names.write(b"./" + os.fsencode(self.path) + b"\0")
            names.seek(0)
            code, stderr = self._follow(cmd, on_item, stdin=names)
        self._stop.check()
        if code != 0:
            return (f"Fetching from the remote store stopped with exit code {code} after "
                    f"{files_text(done.files)}: {rsync_reason(stderr)}. Nothing was changed.")
        # It can have been replaced there since it was counted
        if self.place.is_symlink() or not (self.place.is_dir() if self.is_dir
                                           else self.place.is_file()):
            return self._not_there()
        logger.info("Fetched %s, %d bytes", files_text(done.files), done.size)
        return None

    def _start(self, cmd: list[str], **options):
        with self._lock:
            self._stop.check()
            self._proc = super()._start(cmd, **options)
            return self._proc

    def _not_there(self) -> str:
        return (f"{self.path} is not in snapshot {self.snapshot} on the remote store. "
                "Nothing was changed.")

    def _tidy(self, made: bool) -> None:
        """Remove what was fetched, and the folder of the task when it was made for this."""
        try:
            remove_fetched(self.folder)
            if made:
                self.folder.rmdir()
        except OSError as exc:
            logger.warning("Could not remove what was fetched, in %s: %s", self.folder, exc)
