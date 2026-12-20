"""What changed between two snapshots of a task.

Each snapshot is a complete copy, in which an unchanged file is a hard link to
the same file as in the snapshot before. Two snapshots are compared by walking
them side by side: a file at the same path that is the same file on the disk
(the same inode) did not change; another file there did, as the backup stored
it anew. That happens for a change of content, and also for a change of only
the rights or the owner; when the size and the modification time are the
same and the rights or the owner are not, the change is marked as such. A
symbolic link is compared by where it points.

Read only, and nothing is kept: the comparison is made when it is asked for,
of the whole snapshot or of one folder in it. It yields how far it is now and
then, so the page shows it working and a comparison that was stopped ends
soon, and the result at the end.
"""

import os
import stat
from collections.abc import Iterator
from pathlib import Path

# Files listed per group (added, changed, removed); the others are counted
MAX_LISTED = 2000
_HEARTBEAT = 5000

GROUPS = ("added", "changed", "removed")


class _Result:
    """The changes found, counted per group and per folder, the first
    ``max_listed`` of each group listed."""

    def __init__(self, base: str, max_listed: int):
        self.base = base
        self.max_listed = max_listed
        self.groups = {g: {"count": 0, "size": 0, "files": [], "more": 0} for g in GROUPS}
        self.folders: dict[str, dict] = {}
        self.scanned = 0

    def _folder(self, rel: str) -> str:
        """The folder of *base* that *rel* is in, or "" for a file in *base* itself."""
        inner = rel[len(self.base) + 1:] if self.base else rel
        head, sep, _ = inner.partition("/")
        if not sep:
            return ""
        return f"{self.base}/{head}" if self.base else head

    def add(self, group: str, rel: str, st: os.stat_result | None, **extra) -> None:
        size = st.st_size if st else 0
        if st and stat.S_ISLNK(st.st_mode):
            extra["link"] = True
        found = self.groups[group]
        found["count"] += 1
        found["size"] += size
        if len(found["files"]) < self.max_listed:
            found["files"].append({"path": rel, "size": size, **extra})
        else:
            found["more"] += 1
        key = self._folder(rel)
        folder = self.folders.setdefault(
            key, {"path": key, "added": 0, "changed": 0, "removed": 0, "size": 0})
        folder[group] += 1
        folder["size"] += size

    def as_dict(self) -> dict:
        for found in self.groups.values():
            found["files"].sort(key=lambda f: f["path"])
        folders = sorted(self.folders.values(),
                         key=lambda f: (-f["size"], -(f["added"] + f["changed"] + f["removed"]),
                                        f["path"]))
        return {"groups": self.groups, "folders": folders, "scanned": self.scanned}


def _entries(folder: Path | None) -> dict[str, os.DirEntry]:
    if folder is None:
        return {}
    try:
        with os.scandir(folder) as found:
            return {e.name: e for e in found}
    except OSError:
        return {}


def _is_dir(entry: os.DirEntry) -> bool:
    try:
        return entry.is_dir(follow_symlinks=False)
    except OSError:
        return False


def _lstat(entry: os.DirEntry) -> os.stat_result | None:
    try:
        return entry.stat(follow_symlinks=False)
    except OSError:
        return None


def _change(old: os.DirEntry, new: os.DirEntry) -> str | None:
    """How the file at a path changed between the snapshots: None when it
    is the same file, ``rights`` when only its rights or owner did, else
    ``content``."""
    a, b = _lstat(old), _lstat(new)
    if a is None or b is None:
        return "content"
    if stat.S_ISLNK(a.st_mode) and stat.S_ISLNK(b.st_mode):
        try:
            return None if os.readlink(old.path) == os.readlink(new.path) else "content"
        except OSError:
            return "content"
    if (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino):
        return None
    if (a.st_size == b.st_size and int(a.st_mtime) == int(b.st_mtime)
            and stat.S_IFMT(a.st_mode) == stat.S_IFMT(b.st_mode)):
        same_rights = (a.st_mode, a.st_uid, a.st_gid) == (b.st_mode, b.st_uid, b.st_gid)
        return "content" if same_rights else "rights"
    return "content"


def compare(old: Path | None, new: Path | None, base: str = "",
            max_listed: int = MAX_LISTED) -> Iterator[dict]:
    """Compare the folder *base* in two snapshots: *old* and *new*, the
    folder in each, None where that snapshot does not have it.

    Yields ``{"type": "progress", "scanned"}`` every ``_HEARTBEAT`` entries,
    then ``{"type": "done", "groups", "folders", "scanned"}``: per group
    (added, changed, removed) the number of files, their size (the new size
    for a changed file) and the first *max_listed* files with ``path`` and
    ``size``, a changed one also with ``old_size`` and ``change``
    (``content`` or ``rights``), a symbolic link with ``link``; and per
    folder of *base* the changes under it, the files in *base* itself under
    ``""``, largest first.
    """
    result = _Result(base, max_listed)
    # (path in the snapshot, the folder in the old one, the folder in the new one)
    stack: list[tuple[str, Path | None, Path | None]] = [(base, old, new)]
    while stack:
        rel, old_dir, new_dir = stack.pop()
        before, after = _entries(old_dir), _entries(new_dir)
        for name in sorted(before.keys() | after.keys(), reverse=True):
            result.scanned += 1
            if result.scanned % _HEARTBEAT == 0:
                yield {"type": "progress", "scanned": result.scanned}
            path = f"{rel}/{name}" if rel else name
            a, b = before.get(name), after.get(name)
            a_dir, b_dir = a is not None and _is_dir(a), b is not None and _is_dir(b)
            if a_dir or b_dir:
                stack.append((path, Path(a.path) if a_dir else None,
                              Path(b.path) if b_dir else None))
            if a is not None and not a_dir and b is not None and not b_dir:
                change = _change(a, b)
                if change:
                    a_st = _lstat(a)
                    result.add("changed", path, _lstat(b),
                               old_size=a_st.st_size if a_st else 0, change=change)
                continue
            if a is not None and not a_dir:
                result.add("removed", path, _lstat(a))
            if b is not None and not b_dir:
                result.add("added", path, _lstat(b))
    yield {"type": "done", **result.as_dict()}
