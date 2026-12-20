"""Where the space goes: what a task's snapshots really take on the disk.

Snapshots share every unchanged file through hard links, so adding up the
size of each snapshot folder gives far too much. ``count_task()`` walks the
task folder once and counts each file on the disk once:

- ``used``: the space the task folder takes, every inode counted once; what
  ``du -s`` over the task folder says.
- ``full_copies``: what the snapshots would take as full copies, each counted
  on its own; what ``du -l`` over each snapshot says.
- per snapshot ``added``: what was new or changed since the snapshot before,
  counted in date order, oldest first, so an inode is counted for the first
  snapshot that holds it; what ``du`` says when given every snapshot in one
  call.
- per snapshot ``freed``: what deleting it would free: the inodes whose every
  link is in that snapshot. A file that is also linked from anywhere else, in
  another task as well, is not freed.

Sizes are the blocks a file takes (``st_blocks``), as ``du`` counts them, not
its length. ``kept_by()`` names the retention rules that keep a snapshot, by
the same rules as ``delete_old_backups.sh``.
"""

import os
import re
import stat
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

# The step after sync that counts the space; it does not change whether the
# task succeeded
SPACE_STEP = "space"

# A snapshot folder is named after its date; anything else in the task folder,
# such as a backup in progress, is not a snapshot (see backup.sh)
SNAPSHOT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class SnapshotSpace:
    """The space of one snapshot, in bytes."""

    name: str
    added: int = 0
    freed: int = 0
    full_copy: int = 0


@dataclass
class TaskSpace:
    """The space of a task's folder, in bytes, and of the file system it is on."""

    used: int = 0
    full_copies: int = 0
    store_size: int | None = None
    store_free: int | None = None
    dt_counted: float = 0.0
    snapshots: list[SnapshotSpace] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _blocks(st: os.stat_result) -> int:
    return st.st_blocks * 512


def _walk(path: str, on_entry: Callable[[os.stat_result], None]) -> None:
    """Call *on_entry* with the ``lstat`` of *path* and of everything under
    it, without following symbolic links."""
    st = os.lstat(path)
    on_entry(st)
    if not stat.S_ISDIR(st.st_mode):
        return
    stack = [path]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in entries:
                st = entry.stat(follow_symlinks=False)
                on_entry(st)
                if stat.S_ISDIR(st.st_mode):
                    stack.append(entry.path)


def count_task(task_dir: Path, on_snapshot: Callable[[int, int], None] | None = None) -> TaskSpace:
    """Count the space of a task folder.

    Args:
        task_dir: The task's folder on the local store, with its dated
            snapshots.
        on_snapshot: Called with (snapshots counted, snapshots in all) as each
            snapshot is done, for the progress view.

    Returns:
        The task's space, with its snapshots oldest first.

    Raises:
        OSError: The task folder cannot be read.
    """
    task_dir = Path(task_dir)
    names = sorted(e.name for e in os.scandir(task_dir)
                   if e.is_dir(follow_symlinks=False) and SNAPSHOT_RE.match(e.name))
    result = TaskSpace(dt_counted=time.time())
    seen: set[tuple[int, int]] = set()

    def add_used(st: os.stat_result) -> bool:
        """Count *st* once for the folder; whether it was new."""
        if st.st_nlink > 1 and not stat.S_ISDIR(st.st_mode):
            key = (st.st_dev, st.st_ino)
            if key in seen:
                return False
            seen.add(key)
        result.used += _blocks(st)
        return True

    for done, name in enumerate(names, start=1):
        snapshot = SnapshotSpace(name)
        # Links of inodes with more than one, counted within this snapshot
        links: Counter = Counter()
        sizes: dict[tuple[int, int], tuple[int, int]] = {}

        def on_entry(st: os.stat_result, snapshot=snapshot, links=links, sizes=sizes) -> None:
            size = _blocks(st)
            snapshot.full_copy += size
            if add_used(st):
                snapshot.added += size
            if st.st_nlink == 1 or stat.S_ISDIR(st.st_mode):
                # A directory is always the snapshot's own
                snapshot.freed += size
            else:
                key = (st.st_dev, st.st_ino)
                links[key] += 1
                sizes[key] = (st.st_nlink, size)

        _walk(str(task_dir / name), on_entry)
        snapshot.freed += sum(size for key, (nlink, size) in sizes.items() if links[key] >= nlink)
        result.full_copies += snapshot.full_copy
        result.snapshots.append(snapshot)
        if on_snapshot:
            on_snapshot(done, len(names))

    # The rest of the task folder: its logs, and a backup in progress
    result.used += _blocks(os.lstat(task_dir))
    for entry in os.scandir(task_dir):
        if entry.name not in names:
            _walk(entry.path, add_used)

    try:
        fs = os.statvfs(task_dir)
        result.store_size = fs.f_blocks * fs.f_frsize
        result.store_free = fs.f_bavail * fs.f_frsize
    except OSError:
        pass
    return result


# ----------------------------------------------------------------------------
# Retention: which rule keeps a snapshot
# ----------------------------------------------------------------------------

def _month(today: date, back: int) -> str:
    month, year = today.month - back, today.year
    while month <= 0:
        month += 12
        year -= 1
    return f"{year:04d}-{month:02d}"


def kept_by(names: list[str], today: date | None = None) -> dict[str, list[str]]:
    """The retention rules that keep each snapshot, as ``delete_old_backups.sh``
    applies them: the first snapshot of each of the last 6 years (``yearly``)
    and 13 months (``monthly``), the snapshots of the Mondays of the last 5
    weeks (``weekly``), and those of the last 7 days (``daily``).

    Args:
        names: The snapshot names, dates such as ``2026-12-16``.
        today: The day retention runs; today by default.

    Returns:
        Per name the rules that keep it, in the order yearly, monthly, weekly,
        daily; an empty list for a snapshot the next retention removes.
    """
    today = today or date.today()
    dates = sorted(n for n in names if SNAPSHOT_RE.match(n))
    rules: dict[str, list[str]] = {n: [] for n in names}

    def first_with(prefix: str) -> str | None:
        return next((d for d in dates if d.startswith(prefix + "-")), None)

    keep = {
        "yearly": {first_with(str(today.year - i)) for i in range(6)},
        "monthly": {first_with(_month(today, i)) for i in range(13)},
        "weekly": {(today - timedelta(days=today.weekday() + 7 * i)).isoformat()
                   for i in range(5)},
        "daily": {(today - timedelta(days=i)).isoformat() for i in range(7)},
    }
    for rule, kept in keep.items():
        for name in dates:
            if name in kept:
                rules[name].append(rule)
    return rules
