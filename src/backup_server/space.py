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
its length. Which snapshots are kept, and until when, is in ``retention.py``.
"""

import os
import stat
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .retention import SNAPSHOT_RE

# The step after sync that counts the space; it does not change whether the
# task succeeded
SPACE_STEP = "space"
# Why it did not run after a backup that made nothing
NO_SNAPSHOT = "No new snapshot to count"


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


def _walk(path: str, on_entry: Callable[[os.stat_result, str], None]) -> None:
    """Call *on_entry* with the ``lstat`` and the path of *path* and of everything under
    it, without following symbolic links."""
    st = os.lstat(path)
    on_entry(st, path)
    if not stat.S_ISDIR(st.st_mode):
        return
    stack = [path]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in entries:
                st = entry.stat(follow_symlinks=False)
                on_entry(st, entry.path)
                if stat.S_ISDIR(st.st_mode):
                    stack.append(entry.path)


def count_task(task_dir: Path, on_snapshot: Callable[[int, int], None] | None = None,
               check: Callable[[], None] | None = None,
               on_file: Callable[[str, str, os.stat_result], None] | None = None) -> TaskSpace:
    """Count the space of a task folder.

    Args:
        task_dir: The task's folder on the local store, with its dated
            snapshots.
        on_snapshot: Called with (snapshots counted, snapshots in all) as each
            snapshot is done, for the progress view.
        check: Called for every file; ends the count by raising, as
            ``stop.StopSignal.check`` does.
        on_file: Called for every file in a snapshot, with the snapshot, the
            path and the ``lstat``, for what else wants to know about them.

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

    def add_used(st: os.stat_result, _path: str = "") -> bool:
        """Count *st* once for the folder; whether it was new."""
        if check:
            check()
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

        def on_entry(st: os.stat_result, path: str, snapshot=snapshot, links=links,
                     sizes=sizes) -> None:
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
            if on_file and stat.S_ISREG(st.st_mode):
                on_file(snapshot.name, path, st)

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
# The remote store, over SSH
# ----------------------------------------------------------------------------

# Counts a task folder on the remote store with the tools that are there, in
# POSIX sh: df, du, find and ls, as busybox has them too. It prints one line
# per figure, sizes in kilobytes, and an "error <figure> <message>" line for a
# figure it could not count; it always exits 0. Argument: the task folder.
#   df <size> <free>          the file system (df -Pk)
#   used <kb>                 the task folder, each file once (du -sk)
#   added <snapshot> <kb>     every snapshot in one du call, oldest first
#   full <snapshot> <kb>      the snapshot counted as a full copy (du -skl)
#   freed <snapshot> <kb>     its folders, and its files with one link
REMOTE_SCRIPT = r"""
dir=$1
if ! cd "$dir" 2>/dev/null; then
    echo "error folder cannot open $dir"
    exit 0
fi
first() { printf '%s' "$1" | head -n 1; }
if out=$(df -Pk . 2>&1); then
    printf '%s\n' "$out" | awk 'NR == 2 { print "df", $2, $4 }'
else
    echo "error df $(first "$out")"
fi
if out=$(du -sk . 2>&1); then
    echo "used $(printf '%s' "$out" | awk '{ print $1 }')"
else
    echo "error used $(first "$out")"
fi
snaps=$(ls -1 | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' | LC_ALL=C sort)
[ -n "$snaps" ] || exit 0
if out=$(du -sk $snaps 2>&1); then
    printf '%s\n' "$out" | awk '{ print "added", $2, $1 }'
else
    echo "error added $(first "$out")"
fi
for s in $snaps; do
    if out=$(du -skl "$s" 2>&1); then
        echo "full $s $(printf '%s' "$out" | awk '{ print $1 }')"
    else
        echo "error full $(first "$out")"
        break
    fi
done
for s in $snaps; do
    if out=$(find "$s" \( -type d -o -links 1 \) -exec ls -skd {} + 2>&1); then
        echo "freed $s $(printf '%s\n' "$out" | awk '{ n += $1 } END { print n + 0 }')"
    else
        echo "error freed $(first "$out")"
        break
    fi
done
"""

_FIGURES = {
    "folder": "the task folder",
    "df": "the size and free space of the file system",
    "used": "the space the task takes",
    "added": "what each snapshot added",
    "full": "the size as full copies",
    "freed": "what deleting a snapshot would free",
}


def parse_remote(output: str, dt_counted: float) -> dict:
    """The figures ``REMOTE_SCRIPT`` printed, as ``TaskSpace.as_dict()`` gives
    them for the local store, in bytes, plus ``errors``: per figure it could
    not count, a sentence that says which and why. A figure that was not
    counted is None.
    """
    result: dict = {"used": None, "full_copies": None, "store_size": None,
                    "store_free": None, "dt_counted": dt_counted, "snapshots": [],
                    "errors": []}
    snapshots: dict[str, dict] = {}

    def snapshot(name: str) -> dict:
        if name not in snapshots:
            snapshots[name] = {"name": name, "added": None, "freed": None, "full_copy": None}
        return snapshots[name]

    for line in output.splitlines():
        parts = line.split(" ", 2)
        try:
            if parts[0] == "error" and len(parts) >= 2:
                what = _FIGURES.get(parts[1], parts[1])
                reason = parts[2].strip() if len(parts) > 2 else "no reason given"
                result["errors"].append(f"Could not count {what}: {reason}")
            elif parts[0] == "df" and len(parts) == 3:
                size, free = parts[1], parts[2]
                result["store_size"], result["store_free"] = int(size) * 1024, int(free) * 1024
            elif parts[0] == "used" and len(parts) == 2:
                result["used"] = int(parts[1]) * 1024
            elif parts[0] in ("added", "full", "freed") and len(parts) == 3 \
                    and SNAPSHOT_RE.match(parts[1]):
                key = {"added": "added", "full": "full_copy", "freed": "freed"}[parts[0]]
                snapshot(parts[1])[key] = int(parts[2]) * 1024
        except ValueError:
            result["errors"].append(f"Could not read the count: {line.strip()}")
    result["snapshots"] = [snapshots[n] for n in sorted(snapshots)]
    fulls = [s["full_copy"] for s in result["snapshots"]]
    if fulls and all(f is not None for f in fulls):
        result["full_copies"] = sum(fulls)
    return result

