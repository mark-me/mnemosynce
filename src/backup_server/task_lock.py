"""The lock of a task: who holds it has the snapshots of that task in the local store to itself.

A backup holds it for the whole run, and so does a check, a trial or a restore, and who changes the
pins. It is a lock on a file, so it holds between processes, and ends with the one that has it.
"""

import contextlib
import fcntl
import hashlib
import tempfile
from collections.abc import Iterator
from pathlib import Path


def task_lock_path(work_dir: Path) -> Path:
    """The lock file of the task whose folder in the local store is *work_dir*.

    It is named after the task folder and lives in the temporary directory,
    not in the task folder, which the sync step copies to the remote.
    """
    key = hashlib.sha256(str(Path(work_dir).resolve()).encode()).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"mnemosynce-task-{key}.lock"


@contextlib.contextmanager
def hold_task_lock(work_dir: Path) -> Iterator[bool]:
    """Hold the lock of a task (``task_lock_path``) without waiting.

    Yields:
        True when the caller holds the lock, False when another run has it.
    """
    with open(task_lock_path(work_dir), "a") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)


def task_lock_held(lock_path: str | None) -> bool:
    """Whether a process holds the lock of a task run (see ``BackupTask._task_lock``).

    The lock is tried without waiting and given back at once. A lock held in
    this process by another open file counts as held, as one in another
    process does.

    Args:
        lock_path: The lock file a run wrote down, or None.

    Returns:
        True while a run holds it; False when nothing does, or the file is gone.
    """
    if not lock_path or not Path(lock_path).exists():
        return False
    with open(lock_path, "a") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(lock_file, fcntl.LOCK_UN)
        return False
