"""Pinned snapshots: those the retention leaves, whatever the policy, until they are unpinned.

They are in ``pins.json`` in the task's folder: per snapshot its note, which may be empty.
Whoever changes the file holds the task's lock (``backup_task.hold_task_lock``).

The scripts run this file by itself, so it uses nothing of the rest of Mnemosynce::

    python3 -I pins.py list <task folder>       the pinned snapshots, a line each
    python3 -I pins.py merge <task folder> [<snapshot>...] < <the pins on the remote store>

``merge`` prints the pins for the remote store: those of the task folder, and of the snapshots
named the pins they have there, as another store sent them.
"""

import json
import sys
from datetime import date
from pathlib import Path

FILE = "pins.json"
LONGEST_NOTE = 200

# Why the backup step made no snapshot, which is no failure
PINNED_TODAY = "No new backup: the snapshot of today is pinned"


class PinsError(ValueError):
    """The file with the pins cannot be read, so nobody knows what is pinned."""


def _is_date(name: str) -> bool:
    try:
        return date.fromisoformat(name).isoformat() == name
    except ValueError:
        return False


def _parse(text: str) -> dict[str, str]:
    """The pins in *text*; ValueError when it holds anything else."""
    pins = json.loads(text)
    if not isinstance(pins, dict) or not all(
            _is_date(name) and isinstance(note, str) for name, note in pins.items()):
        raise ValueError("not a note per snapshot")
    return pins


def read(task_dir: Path) -> dict[str, str]:
    """Per pinned snapshot its note; empty when nothing was ever pinned.

    Raises:
        PinsError: When the file is there and cannot be read.
    """
    path = task_dir / FILE
    try:
        return _parse(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as exc:
        raise PinsError(f"The file that says which snapshots are pinned cannot be read, so no "
                        f"snapshot is replaced or removed: {path}. Put it right, or remove it "
                        f"when none is pinned.") from exc


def write(task_dir: Path, pins: dict[str, str]) -> None:
    """Write the pins down. The file stays when there are none: the sync sends it only when it
    is there, and the remote store must hear that the last one was unpinned."""
    new = task_dir / f"{FILE}.new"
    new.write_text(_written(pins), encoding="utf-8")
    new.replace(task_dir / FILE)


def _written(pins: dict[str, str]) -> str:
    return json.dumps(pins, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def note_of(text: str) -> str:
    """A note as it is kept: one line, and not too long."""
    return " ".join(text.split())[:LONGEST_NOTE].rstrip()


def forget_removed(task_dir: Path) -> None:
    """Drop the pins of snapshots that were removed by hand, so that a new one of the same day
    is not pinned."""
    pins = read(task_dir)
    # A folder that is not there now, such as a drive that is not mounted, says nothing
    if not pins or not task_dir.is_dir():
        return
    there = {name: note for name, note in pins.items() if (task_dir / name).is_dir()}
    if there != pins:
        write(task_dir, there)


def _main(command: str, folder: str, *others: str) -> None:
    pins = read(Path(folder))
    if command == "list":
        print("".join(f"{name}\n" for name in sorted(pins)), end="")
        return
    theirs = sys.stdin.read()
    known = _parse(theirs) if theirs.strip() else {}
    print(_written({name: known[name] for name in others if name in known} | pins), end="")


if __name__ == "__main__":
    try:
        _main(*sys.argv[1:])
    except ValueError as problem:
        sys.exit(str(problem))
