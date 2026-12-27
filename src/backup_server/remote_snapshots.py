"""Look in the snapshots of a task on the remote store. It only reads.

One ``sh`` script per look runs there, over SSH with the login and key of the sync, and rsync
there lists the folder, as both are there for the sync already. A store that is a folder on this
server gets the same script, without SSH.

A path never leads outside its snapshot. The names are checked before they are sent
(``snapshot_entries.split_path``), and the script goes into the folder first and then looks where
it is: when a link was on the way, that is another place than was asked for, and nothing is
listed. It lists the folder it is in, so nothing can be put in its place in between. A link in the
folder is shown as a link.

Every look ends within ``TIME_LIMIT``, or as soon as it is asked to stop.
"""

import calendar
import re
import subprocess
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import pins
from .backup_task import what_went_wrong
from .look_in_source import name_in_list
from .remote import remote, why_not_used
from .restore import Count
from .retention import SNAPSHOT_RE
from .shell import run_script
from .snapshot_entries import Entry, NotInSnapshot, as_shown, split_path
from .stop import StopSignal

#: How many seconds a look may take
TIME_LIMIT = 20


class CannotLook(Exception):
    """The remote store did not answer, or refused: the text says why."""


class TookTooLong(CannotLook):
    """The time was up. ``lines`` is what it had said by then."""

    def __init__(self, timeout: float, said: str) -> None:
        super().__init__(f"no answer within {timeout:g} seconds")
        self.lines = said.split("\n")[:-1]


@dataclass
class Snapshots:
    """The snapshots of a task on the remote store."""

    #: Newest first. Each is whole: the sync gives it its name when all of it is there
    names: list[str] = field(default_factory=list)
    #: Per pinned snapshot its note
    pins: dict[str, str] = field(default_factory=dict)


# Goes into the store ($1) and the task's folder there ($2). The last line of all output is "end",
# so a connection that drops halfway is not taken for a short list.
INTO_TASK = r"""
unset CDPATH
LC_ALL=C TZ=UTC0
export LC_ALL TZ
fail() { echo "error $1"; exit 0; }
here() { pwd -P; echo x; }
cd -- "$1" 2>/dev/null || fail store
if ! [ -d "./$2" ]; then fail none; fi
cd -- "./$2" 2>/dev/null || fail task
"""

# Goes on to the folder of a file or folder: $3 is that folder, the snapshot in front, and $4 the
# name in it; for the snapshot itself $3 is empty. $now is where that is.
TO_ENTRY = INTO_TASK + r"""
task=$(here)
if [ -n "$3" ]; then
    cd -- "./$3" 2>/dev/null || {
        if [ -d "./$3" ]; then fail unread; else fail gone; fi
    }
fi
now=$(here)
[ "${now%??}" = "${task%??}${3:+/$3}" ] || fail gone
[ -L "./$4" ] && fail gone
"""

_SNAPSHOTS = INTO_TASK + r"""
[ -r . ] || fail task
for name in ????-??-??; do
    if [ -d "$name" ] && ! [ -L "$name" ]; then echo "snapshot $name"; fi
done
if [ -f pins.json ] && [ -r pins.json ]; then
    printf 'pins '
    head -c 1000000 pins.json | tr -d '\n'
    echo
fi
echo end
"""

# $3 is the snapshot with the path in it. A name in ``unread`` that holds a line break is not
# recognised, and is then only not marked.
_FOLDER = INTO_TASK + r"""
task=$(here)
cd -- "./$3" 2>/dev/null || {
    if [ -d "./$3" ]; then fail unread; else fail gone; fi
}
now=$(here)
[ "${now%??}" = "${task%??}/$3" ] || fail gone
[ -r . ] || fail unread
for name in * .[!.]* ..?*; do
    [ -r "$name" ] || [ -L "$name" ] || ! [ -e "$name" ] || printf 'unread %s\n' "$name"
done
rsync -dl --list-only -8 ./
code=$?
case $code in 0|23|24) echo end ;; *) exit $code ;; esac
"""

# $3 is the snapshot, and what follows are paths in it. A path is said by its number, as a name can
# hold a line break
_PRESENT = INTO_TASK + r"""
cd -- "./$3" 2>/dev/null || {
    if [ -d "./$3" ]; then fail unread; else fail gone; fi
}
shift 3
at=0
for path in "$@"; do
    if [ -e "./$path" ] || [ -L "./$path" ]; then echo "$at"; fi
    at=$((at + 1))
done
echo end
"""

# rsync counts: it would copy to a name that is not there, and with -n does nothing
_MEASURE = TO_ENTRY + r"""
if [ -d "./$4" ]; then echo 'kind dir'
elif [ -f "./$4" ]; then echo 'kind file'
else fail gone
fi
rsync -an --stats "./$4" ./.mnemosynce-counts
code=$?
case $code in 0) echo end ;; 23) fail unread ;; *) exit $code ;; esac
"""
# rsync before 3.1 leaves out "regular"
_COUNT_RE = re.compile(r"Number of (?:regular )?files transferred: ([\d,.]+)")
_SIZE_RE = re.compile(r"Total file size: ([\d,.]+)")

# -rw-r--r--          5,000 2026/12/27 14:19:54 the name
_LINE_RE = re.compile(r"[-a-zA-Z]\S{9,} +([\d,.]+) (\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) (.+)")
_KINDS = {"-": "file", "d": "dir", "l": "link"}


def snapshots(store: str, task: str, ssh_config: Path | None = None,
              stop: StopSignal | None = None, timeout: float = TIME_LIMIT) -> Snapshots:
    """The snapshots of *task* on the remote store; none when nothing was sent there yet.

    Args:
        store: ``dir_backup_remote``.
        ssh_config: The SSH config of the backups.
        stop: Ends the look when it is asked to.

    Raises:
        CannotLook: With the reason.
        Stopped: It was asked to stop.
    """
    found = Snapshots()
    for line in _look(store, _SNAPSHOTS, [task], ssh_config, stop, timeout) or []:
        word, _space, rest = line.partition(" ")
        if word == "snapshot" and SNAPSHOT_RE.match(rest):
            found.names.append(rest)
        elif word == "pins":
            try:
                found.pins = pins.parse(rest)
            except (ValueError, RecursionError):
                continue  # Damaged there: the snapshots are what matters here
    found.names.sort(reverse=True)
    return found


def folder(store: str, task: str, snapshot: str, path: str = "", ssh_config: Path | None = None,
           stop: StopSignal | None = None, timeout: float = TIME_LIMIT) -> tuple[list[Entry], int]:
    """What is in a folder of a snapshot, as ``snapshot_entries.as_shown()`` gives it. The
    arguments that ``snapshots()`` has too are the same.

    Args:
        path: The folder in the snapshot, such as ``photos/2026``; ``""`` is the snapshot itself.

    Raises:
        NotInSnapshot: The snapshot or the folder is not there, or a link is on the way.
        PermissionError: The login may not read the folder.
        CannotLook, Stopped: As ``snapshots()``.
    """
    if not SNAPSHOT_RE.fullmatch(snapshot):
        raise NotInSnapshot(snapshot)
    where = "/".join([snapshot, *split_path(path)])
    lines = _look(store, _FOLDER, [task, where], ssh_config, stop, timeout)
    if lines is None:
        raise NotInSnapshot(path)
    unread = {line.removeprefix("unread ") for line in lines if line.startswith("unread ")}
    entries = [entry for line in lines if not line.startswith("unread ")
               and (entry := entry_of(line)) and entry.name != "."]
    return as_shown(replace(entry, readable=entry.name not in unread) for entry in entries)


def present(store: str, task: str, snapshot: str, paths: list[str],
            ssh_config: Path | None = None, stop: StopSignal | None = None,
            timeout: float = TIME_LIMIT) -> set[int]:
    """Which of *paths* are in the snapshot, by their place in the list. For a few paths, that
    come from a snapshot; the other arguments are those of ``folder()``.

    Raises:
        NotInSnapshot: The snapshot is not there.
        PermissionError: The login may not go into it.
        CannotLook, Stopped: As ``snapshots()``.
    """
    lines = _look(store, _PRESENT, [task, snapshot, *paths], ssh_config, stop, timeout)
    if lines is None:
        raise NotInSnapshot(snapshot)
    return {int(line) for line in lines if line.isdigit()}


def measure(store: str, task: str, snapshot: str, path: str, ssh_config: Path | None = None,
            stop: StopSignal | None = None, timeout: float = TIME_LIMIT,
            must_count: bool = True) -> tuple[str, Count]:
    """Whether *path* is a ``file`` or a ``dir``, and how many files of what size are in it. The
    other arguments are those of ``folder()``, and *path* is not empty.

    Args:
        must_count: When False, and the time is up while a large folder is counted, the count is
            not ``complete`` and says nothing.

    Raises:
        NotInSnapshot: It is not there, is something else, or a link is on the way.
        PermissionError: The login may not read a folder in it.
        CannotLook, Stopped: As ``snapshots()``.
    """
    if not SNAPSHOT_RE.fullmatch(snapshot):
        raise NotInSnapshot(snapshot)
    *folders, name = [snapshot, *split_path(path)]
    try:
        lines = _look(store, _MEASURE, [task, "/".join(folders), name], ssh_config, stop, timeout)
    except TookTooLong as exc:
        if must_count or "kind dir" not in exc.lines:
            raise
        return "dir", Count(complete=False)
    if lines is None:
        raise NotInSnapshot(path)
    said = "\n".join(lines)
    files, size = _COUNT_RE.search(said), _SIZE_RE.search(said)
    if not files or not size:
        raise CannotLook("rsync there gave no count")
    return (lines[0].removeprefix("kind "),
            Count(_number(files[1]), _number(size[1])))


def _number(text: str) -> int:
    return int(re.sub(r"\D", "", text))


def entry_of(line: str) -> Entry | None:
    """What a line of ``rsync --list-only -8`` is about, as readable; None for another line."""
    match = _LINE_RE.fullmatch(line)
    if not match:
        return None
    kind = _KINDS.get(line[0], "other")
    name, _arrow, target = match[3].partition(" -> ") if kind == "link" else (match[3], "", "")
    return Entry(
        name=name_in_list(name), kind=kind, readable=True,
        size=_number(match[1]) if kind == "file" else None,
        mtime=calendar.timegm(time.strptime(match[2], "%Y/%m/%d %H:%M:%S")),
        target=name_in_list(target) if kind == "link" else None)


def _look(store: str, script: str, args: list[str], ssh_config: Path | None,
          stop: StopSignal | None, timeout: float) -> list[str] | None:
    """The lines a script printed in the folder of a task; None when it is not there."""
    if reason := why_not_used(store):
        raise CannotLook(reason)
    there = remote(store)
    stop = stop or StopSignal()
    try:
        result = run_script(there, script, [there.path if there else store, *args], ssh_config,
                            stop, timeout)
    except subprocess.TimeoutExpired as exc:
        raise TookTooLong(timeout, exc.stdout or "") from exc
    except OSError as exc:
        raise CannotLook(f"ssh could not be started: {exc}") from exc
    stop.check()
    # Not splitlines(), which also breaks a line at signs that a name can hold
    lines = result.stdout.split("\n")[:-1]
    last = lines.pop() if lines else ""
    if last == "end":
        return lines
    word, _space, why = last.partition(" ")
    if word != "error" or result.returncode:
        raise CannotLook(what_went_wrong(result) if result.returncode
                         else "the connection was closed too early")
    if why in ("none", "gone"):
        return None
    raise refused(why, store, args[0])


def refused(why: str, store: str, task: str) -> Exception:
    """What to raise for the ``fail`` of a script that starts with ``INTO_TASK``."""
    if why in ("none", "gone"):
        return NotInSnapshot(task)
    if why == "unread":
        return PermissionError(task)
    return CannotLook(f"The folder {store if why == 'store' else f'{store}/{task}'} "
                      "cannot be opened there")
