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
the same rules as ``delete_old_backups.sh``, and ``retention()`` adds until
when they keep it.
"""

import os
import re
import stat
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

# The step after sync that counts the space; it does not change whether the
# task succeeded
SPACE_STEP = "space"
# Why it did not run after a backup that made nothing
NO_SNAPSHOT = "No new snapshot to count"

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


def count_task(task_dir: Path, on_snapshot: Callable[[int, int], None] | None = None,
               check: Callable[[], None] | None = None) -> TaskSpace:
    """Count the space of a task folder.

    Args:
        task_dir: The task's folder on the local store, with its dated
            snapshots.
        on_snapshot: Called with (snapshots counted, snapshots in all) as each
            snapshot is done, for the progress view.
        check: Called for every file; ends the count by raising, as
            ``stop.StopSignal.check`` does.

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


def _monday(day: date) -> date:
    """The Monday of the week *day* is in."""
    return day - timedelta(days=day.weekday())


def kept_by(names: list[str], today: date | None = None) -> dict[str, list[str]]:
    """The retention rules that keep each snapshot, as ``delete_old_backups.sh``
    applies them: the first snapshot of each of the last 6 years (``yearly``),
    13 months (``monthly``) and 5 weeks, which start on Monday (``weekly``),
    and those of the last 7 days (``daily``). A snapshot dated after today, as
    there are when the clock is behind, counts as one of the last 7 days.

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

    def first_of_week(back: int) -> str | None:
        monday = _monday(today) - timedelta(days=7 * back)
        start, end = monday.isoformat(), (monday + timedelta(days=7)).isoformat()
        return next((d for d in dates if start <= d < end), None)

    keep = {
        "yearly": {first_with(str(today.year - i)) for i in range(6)},
        "monthly": {first_with(_month(today, i)) for i in range(13)},
        "weekly": {first_of_week(i) for i in range(5)},
        "daily": {(today - timedelta(days=i)).isoformat() for i in range(7)}
                 | {d for d in dates if d > today.isoformat()},
    }
    for rule, kept in keep.items():
        for name in dates:
            if name in kept:
                rules[name].append(rule)
    return rules


# With more than this between two snapshots, one of the dates may be of a wrong clock: no
# schedule leaves more than a year out
_LONGEST_GAP = timedelta(days=366)
_NEWEST = 7


def doubtful_dates(names: list[str]) -> str | None:
    """Why the retention must not trust the dates of the snapshots, or None.

    When the server's clock was far ahead during a backup, every older snapshot
    is outside the rules at once. Only the newest snapshots are looked at, so
    after a real pause of more than a year the retention goes on by itself.

    Args:
        names: The snapshot names, dates such as ``2026-12-16``.
    """
    dates = sorted(n for n in names if SNAPSHOT_RE.match(n))[-_NEWEST:]
    for earlier, later in pairwise(dates):
        try:
            gap = date.fromisoformat(later) - date.fromisoformat(earlier)
        except ValueError:  # a folder that is named like a date
            continue
        if gap > _LONGEST_GAP:
            return (f"No old snapshots were removed: there is more than a year between those of "
                    f"{earlier} and {later}, so the server's clock may be wrong, or have been "
                    f"wrong. Check the clock, and remove the snapshot with the wrong date. When "
                    f"both dates are right, this ends by itself after a few more backups.")
    return None


def _last_of_month(year: int, month: int) -> date:
    """The last day of a month, where ``month`` may run past 12."""
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return following - timedelta(days=1)


def _kept_until(name: str, rule: str) -> date:
    """The last day ``rule`` keeps the snapshot ``name``, by the windows of
    ``kept_by()``."""
    day = date.fromisoformat(name)
    if rule == "daily":
        return day + timedelta(days=6)
    if rule == "weekly":       # through the Sunday of the fifth week, whatever its day
        return _monday(day) + timedelta(days=34)
    if rule == "monthly":
        return _last_of_month(day.year, day.month + 12)
    return date(day.year + 5, 12, 31)


_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")


def _rule_in_words(name: str, rule: str) -> str:
    """A rule that keeps the snapshot ``name``, in words, for its tooltip; the
    month in English, whatever the server's locale."""
    day = date.fromisoformat(name)
    if rule == "yearly":
        return f"The first snapshot of {day.year}: kept for 6 years"
    if rule == "monthly":
        return f"The first snapshot of {_MONTHS[day.month - 1]} {day.year}: kept for 13 months"
    if rule == "weekly":
        return "The first snapshot of its week: kept for 5 weeks"
    return "A snapshot of the last 7 days: kept for 7 days"


def retention(names: list[str], today: date | None = None) -> dict[str, dict]:
    """How long the retention keeps each snapshot, for the pages.

    Args:
        names: The snapshot names, dates such as ``2026-12-16``.
        today: The day retention runs; today by default.

    Returns:
        Per name ``rules``, the rules that keep it as ``kept_by()`` gives them,
        each with its ``rule``, ``label`` and ``title`` (the rule in words), and
        ``until``, the last day a rule still keeps it as ``YYYY-MM-DD``; None
        when no rule keeps it, so the next retention removes it.
    """
    result = {}
    for name, rules in kept_by(names, today).items():
        result[name] = {
            "rules": [{"rule": r, "label": r.capitalize(), "title": _rule_in_words(name, r)}
                      for r in rules],
            "until": max(_kept_until(name, r) for r in rules).isoformat() if rules else None,
        }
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

