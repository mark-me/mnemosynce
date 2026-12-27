"""Browse the snapshots of the local store, and download from them.

Read only: nothing here writes to a snapshot. A snapshot is a dated folder in
the task's folder (``space.SNAPSHOT_RE``); the ``.in-progress-`` and
``.replaced-`` folders of a run are not snapshots, so they are never shown.

A path in a snapshot never leads outside it: ``resolve()`` takes it one name
at a time, refuses ``..``, empty names and the like, and each folder on the
way must be a real folder, not a symbolic link. A symbolic link is shown as a
link, with its target as text, and is never followed: not when browsing, not
for a download, and not in an archive. A file is opened with ``O_NOFOLLOW``,
so a link put in its place in the meantime is not followed either.

A folder downloads as a zip archive, written while it is sent (``zip_stream``):
nothing is copied to a temporary folder, and the download starts at once. The
files are stored as they are, not compressed, so the archive streams at the
speed of the disk. What cannot go in (a file it may not read, a link, a
special file) is left out and listed in ``NOT-INCLUDED.txt`` at the end of
the archive, instead of failing the download.
"""

import os
import stat
import threading
import time
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from backup_server import pins
from backup_server.retention import SNAPSHOT_RE
from web.i18n import _

# A folder shows at most this many entries; the page says how many there are
MAX_ENTRIES = 5000
# Archives written at the same time: each holds one of the web app's threads for
# as long as it downloads, and the progress view needs threads too
MAX_ARCHIVES = 2
NOT_INCLUDED = "NOT-INCLUDED.txt"
_CHUNK = 1024 * 1024
# The earliest time a zip archive can hold
_ZIP_EPOCH = time.mktime((1980, 1, 1, 0, 0, 0, 0, 0, -1))

_archives = threading.BoundedSemaphore(MAX_ARCHIVES)


class NotInSnapshot(Exception):
    """The path does not name something in the snapshot that may be shown."""


@dataclass(frozen=True)
class Entry:
    """A file, folder or link in a snapshot folder, as ``lstat`` sees it."""

    name: str
    kind: str          # "dir", "file", "link" or "other"
    size: int | None   # bytes, for a file
    mtime: float
    readable: bool
    target: str | None = None  # where a link points, as text


def snapshots(task_dir: Path) -> list[str]:
    """The task's snapshots, newest first; empty when its folder is missing."""
    try:
        with os.scandir(task_dir) as entries:
            names = [e.name for e in entries
                     if SNAPSHOT_RE.match(e.name) and e.is_dir(follow_symlinks=False)]
    except OSError:
        return []
    return sorted(names, reverse=True)


def pins_of(config: dict, task: str) -> dict[str, str]:
    """The pins of a task (``backup_server.pins``), for a page that only shows them: none when
    they cannot be read, which the page with the snapshots says."""
    store = config.get("dir_backup_local")
    try:
        return pins.read(Path(store) / task) if isinstance(store, str) and store else {}
    except pins.PinsError:
        return {}


def split_path(path: str) -> list[str]:
    """The names of a path in a snapshot, such as ``photos/2026``; ``""`` is
    the snapshot itself. Refuses ``..``, ``.``, empty names, a backslash and
    a NUL, so the names stay within the folder they are looked up in."""
    if not path:
        return []
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", "..") or "\\" in part or "\0" in part:
            raise NotInSnapshot(path)
    return parts


def resolve(task_dir: Path, snapshot: str, path: str) -> tuple[Path, os.stat_result]:
    """The place *path* names in *snapshot*, and its ``lstat``.

    Every folder on the way must be a real folder: a symbolic link to a folder
    is not followed. The last name may be anything, a link included; the
    caller decides what to do with it.

    Raises:
        NotInSnapshot: The snapshot or the path does not exist, or would lead
            outside the snapshot.
    """
    # The snapshot as the task's folder lists it, not as asked for
    found = snapshots(task_dir)
    if snapshot not in found:
        raise NotInSnapshot(snapshot)
    root = os.path.normpath(os.path.join(task_dir, found[found.index(snapshot)]))
    parts = split_path(path)
    # Already refused name by name; checked once more as a whole
    full = os.path.normpath(os.path.join(root, *parts))
    if full != root and not full.startswith(root + os.sep):
        raise NotInSnapshot(path)
    place = Path(full)
    try:
        # Each folder on the way, from the snapshot down, must be a real folder
        for folder in reversed(place.parents[:len(parts)]):
            if not stat.S_ISDIR(os.lstat(folder).st_mode):
                raise NotInSnapshot(path)
        st = os.lstat(place)
    except OSError as exc:
        raise NotInSnapshot(path) from exc
    return place, st


def kind_of(st: os.stat_result) -> str:
    if stat.S_ISDIR(st.st_mode):
        return "dir"
    if stat.S_ISREG(st.st_mode):
        return "file"
    if stat.S_ISLNK(st.st_mode):
        return "link"
    return "other"


def list_folder(folder: Path) -> tuple[list[Entry], int]:
    """The entries of *folder*, folders first, then by name, at most
    ``MAX_ENTRIES``; and how many there are in all."""
    entries = []
    with os.scandir(folder) as found:
        for e in found:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            kind = kind_of(st)
            target = None
            if kind == "link":
                try:
                    target = os.readlink(e.path)
                except OSError:
                    target = "?"
            entries.append(Entry(
                name=e.name, kind=kind, mtime=st.st_mtime,
                size=st.st_size if kind == "file" else None,
                readable=kind == "link" or os.access(e.path, os.R_OK, follow_symlinks=False),
                target=target,
            ))
    entries.sort(key=lambda e: (e.kind != "dir", e.name.casefold(), e.name))
    return entries[:MAX_ENTRIES], len(entries)


def open_file(place: Path):
    """*place* opened to read, without following a link put there."""
    fd = os.open(place, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise NotInSnapshot(str(place))
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def try_archive() -> bool:
    """Take one of the ``MAX_ARCHIVES`` places for an archive; False when all
    are taken. ``release_archive`` gives it back."""
    return _archives.acquire(blocking=False)


def release_archive() -> None:
    """Give back the place ``try_archive`` took."""
    _archives.release()


class _Pipe:
    """A write-only, unseekable stream that keeps what is written until it is
    taken; ``zipfile`` writes an archive to it as it goes."""

    def __init__(self):
        self._chunks: list[bytes] = []

    def write(self, data) -> int:
        self._chunks.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data, self._chunks = b"".join(self._chunks), []
        return data


def _zip_time(mtime: float) -> tuple:
    return time.localtime(max(mtime, _ZIP_EPOCH))[:6]


def zip_stream(folder: Path, root_name: str) -> Iterator[bytes]:
    """A zip archive of *folder*, as it is written: everything under it in
    the folder *root_name*, files stored as they are, and ``NOT-INCLUDED.txt``
    with what was left out and why."""
    pipe = _Pipe()
    left_out: list[str] = []
    with zipfile.ZipFile(pipe, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        stack = [(folder, root_name)]
        while stack:
            here, arc_dir = stack.pop()
            try:
                st = os.lstat(here)
                zf.writestr(_dir_info(arc_dir, st), b"")
                with os.scandir(here) as found:
                    children = sorted(found, key=lambda e: e.name)
            except OSError as exc:
                left_out.append(f"{arc_dir}/: {exc.strerror or exc}")
                continue
            subfolders = []
            for child in children:
                arc_name = f"{arc_dir}/{child.name}"
                try:
                    st = child.stat(follow_symlinks=False)
                except OSError as exc:
                    left_out.append(f"{arc_name}: {exc.strerror or exc}")
                    continue
                kind = kind_of(st)
                if kind == "dir":
                    subfolders.append((Path(child.path), arc_name))
                elif kind == "link":
                    left_out.append(f"{arc_name}: "
                                    + _("a symbolic link, to %(place)s", place=_link(child.path)))
                elif kind == "other":
                    left_out.append(f"{arc_name}: " + _("not a regular file"))
                else:
                    yield from _add_file(zf, pipe, Path(child.path), arc_name, left_out)
            stack.extend(reversed(subfolders))
        if left_out:
            text = _("Left out of this archive:") + "\n\n" + "\n".join(left_out) + "\n"
            zf.writestr(f"{root_name}/{NOT_INCLUDED}", text)
    yield pipe.take()


def _dir_info(arc_dir: str, st: os.stat_result) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(arc_dir + "/", _zip_time(st.st_mtime))
    info.external_attr = (0o40755 << 16) | 0x10
    return info


def _link(path: str) -> str:
    try:
        return os.readlink(path)
    except OSError:
        return "?"


def _add_file(zf: zipfile.ZipFile, pipe: _Pipe, path: Path, arc_name: str,
              left_out: list[str]) -> Iterator[bytes]:
    try:
        src = open_file(path)
    except (OSError, NotInSnapshot) as exc:
        left_out.append(f"{arc_name}: {getattr(exc, 'strerror', None) or _('cannot be read')}")
        return
    with src:
        st = os.fstat(src.fileno())
        info = zipfile.ZipInfo(arc_name, _zip_time(st.st_mtime))
        info.external_attr = (stat.S_IMODE(st.st_mode) | stat.S_IFREG) << 16
        info.file_size = st.st_size
        with zf.open(info, "w") as dest:
            while chunk := src.read(_CHUNK):
                dest.write(chunk)
                yield pipe.take()
    yield pipe.take()


# --- finding a file -----------------------------------------------------------------

# Paths a search follows at most; the files found after that are counted, not listed
MAX_FOUND = 1000
# Searches at the same time, each walking every snapshot of a task in a thread
MAX_SEARCHES = 1
MAX_QUERY = 200
# A search says where it is after this many entries, also when it finds nothing,
# so the page shows it working and a search that was stopped ends soon
_HEARTBEAT = 5000

_searches = threading.BoundedSemaphore(MAX_SEARCHES)


def try_search() -> bool:
    """Take the place for a search; False when it is taken."""
    return _searches.acquire(blocking=False)


def release_search() -> None:
    """Give back the place ``try_search`` took."""
    _searches.release()


def _walk_files(root: str, prefix: str = "") -> Iterator[tuple[str, os.DirEntry] | None]:
    """The regular files under *root*, as (path in the snapshot, entry), and
    None every ``_HEARTBEAT`` entries. Links are not followed."""
    count = 0
    stack = [(root, prefix)]
    while stack:
        here, rel = stack.pop()
        try:
            with os.scandir(here) as found:
                entries = list(found)
        except OSError:
            continue
        for entry in entries:
            count += 1
            if count % _HEARTBEAT == 0:
                yield None
            path = f"{rel}/{entry.name}" if rel else entry.name
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append((entry.path, path))
                elif entry.is_file(follow_symlinks=False):
                    yield path, entry
            except OSError:
                continue


def find_files(task_dir: Path, query: str, max_found: int = MAX_FOUND) -> Iterator[dict]:
    """Find the files whose name holds *query* (case ignored) in every
    snapshot of a task, and the versions of each, as they are found.

    The snapshots are walked oldest first. A version is a file that is the
    same file on the disk (the same inode, as the hard links of the snapshots
    make it) in snapshots that follow each other; a file whose content, rights
    or owner changed is a new file, so a new version, and so is a file that
    was gone for a snapshot and came back.

    Yields, as plain dicts:
        ``{"type": "snapshot", "snapshot", "done", "total"}`` when it starts on
        a snapshot; ``{"type": "progress", "snapshot", "scanned"}`` now and
        then within one; after each snapshot, ``{"type": "file", "path",
        "versions"}`` for every file it found there, each version with
        ``first``, ``last`` (snapshots), ``size`` and ``mtime``; and at the
        end ``{"type": "done", "files", "more"}``, *more* being the paths
        found beyond *max_found*, which are not followed.
    """
    needle = query.casefold()
    names = sorted(snapshots(task_dir))
    found: dict[str, list[dict]] = {}
    more: set[str] = set()
    for index, snapshot in enumerate(names):
        yield {"type": "snapshot", "snapshot": snapshot, "done": index, "total": len(names)}
        changed = []
        scanned = 0
        for item in _walk_files(os.path.join(task_dir, snapshot)):
            if item is None:
                scanned += _HEARTBEAT
                yield {"type": "progress", "snapshot": snapshot, "scanned": scanned}
                continue
            path, entry = item
            if needle not in entry.name.casefold():
                continue
            if path not in found:
                if len(found) >= max_found:
                    more.add(path)
                    continue
                found[path] = []
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            versions = found[path]
            last = versions[-1] if versions else None
            if last and last["inode"] == st.st_ino and last["index"] == index - 1:
                last["last"], last["index"] = snapshot, index
            else:
                versions.append({"first": snapshot, "last": snapshot, "index": index,
                                 "inode": st.st_ino, "size": st.st_size, "mtime": st.st_mtime})
            changed.append(path)
        for path in sorted(changed):
            yield {"type": "file", "path": path, "versions": [
                {k: v[k] for k in ("first", "last", "size", "mtime")} for v in found[path]
            ]}
    yield {"type": "done", "files": len(found), "more": len(more), "total": len(names)}
