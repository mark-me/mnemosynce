"""Large files that keep changing, such as the disk of a virtual machine: a snapshot keeps a file
that changed again as a whole, so each of them takes the space of the file.

``Changes`` finds them in the snapshots there are. ``space.count_task()`` goes through every file
of those after a backup, and shows it each one; no snapshot is read an extra time. A source without
snapshots yet has ``virtual_disks.py``.
"""

import os
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

#: A file is large from this many bytes
LARGE = 10**9

#: How many snapshots, the newest, are looked at for changes
LAST = 7

#: Of how many a file must have changed: once can be anything
FEWEST_CHANGES = 2

#: With fewer snapshots than this, they say nothing yet
FEWEST_SNAPSHOTS = FEWEST_CHANGES + 1


@dataclass(frozen=True)
class ChangingFile:
    """A large file that the snapshots keep again and again."""

    #: From the source
    path: str
    #: What it takes on the disk now, in bytes: a virtual disk can say that it is larger
    size: int
    #: In how many of the last snapshots it is another file than in the one before
    changed: int
    #: How many of the last snapshots have it, and so has the one before
    compared: int
    #: What it takes in all snapshots together, in bytes
    copies: int


class Changes:
    """Collects the large files of a task's snapshots, and says which of them keep changing."""

    def __init__(self, task_dir: Path) -> None:
        self._start = len(str(task_dir)) + 1
        # Per file, in each snapshot that has it: which one on the disk, and what it takes
        self._files: dict[str, dict[str, tuple[int, int]]] = defaultdict(dict)

    def see(self, snapshot: str, path: str, st: os.stat_result) -> None:
        """A file of a snapshot, by its full path; for ``on_file`` of ``space.count_task()``."""
        size = st.st_blocks * 512
        if size >= LARGE:
            name = path[self._start + len(snapshot) + 1:]
            self._files[name][snapshot] = (st.st_ino, size)

    def found(self, snapshots: list[str]) -> list[ChangingFile]:
        """The files that keep changing, the ones that take the most first.

        Args:
            snapshots: All snapshots of the task, oldest first.
        """
        pairs = list(zip(snapshots, snapshots[1:], strict=False))[-LAST:]
        found = []
        for path, seen in self._files.items():
            both = [(seen[old], seen[new]) for old, new in pairs if old in seen and new in seen]
            changed = sum(old[0] != new[0] for old, new in both)
            # One that is not in the newest snapshot is gone, or left out by now
            if changed < max(FEWEST_CHANGES, len(both) / 2) or snapshots[-1] not in seen \
                    or not can_be_named(path):
                continue
            found.append(ChangingFile(path, seen[snapshots[-1]][1], changed, len(both),
                                      sum(dict(seen.values()).values())))
        return sorted(found, key=lambda one: (-one.copies, one.path))


def can_be_named(path: str) -> bool:
    """Whether the configuration can have the path: not one that is no text, or that has a line
    end in it, which a pattern to leave out cannot have."""
    try:
        path.encode()
    except UnicodeEncodeError:
        return False
    return not {"\n", "\r"} & set(path)
