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

A folder downloads as a zip archive, written while it is sent
(``zip_stream``, ``web.zip_archive``).
"""

import os
import stat
import threading
from collections.abc import Iterator
from pathlib import Path

from backup_server import pins
from backup_server.retention import SNAPSHOT_RE
from backup_server.snapshot_entries import Entry, NotInSnapshot, as_shown, split_path
from web.i18n import _
from web.zip_archive import ZipArchive

# Archives written at the same time: each holds one of the web app's threads for
# as long as it downloads, and the progress view needs threads too
MAX_ARCHIVES = 2

_archives = threading.BoundedSemaphore(MAX_ARCHIVES)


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
    if not isinstance(store, str) or not store:
        return {}
    try:
        # The name as the store has it, not as asked for
        names = os.listdir(store)
        return pins.read(Path(store) / names[names.index(task)]) if task in names else {}
    except (OSError, pins.PinsError):
        return {}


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
    return as_shown(entries)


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


def no_place() -> str:
    """What to say when ``try_archive`` found none."""
    return _("%(count)s folders are being downloaded already; try again when one has finished.",
             count=MAX_ARCHIVES)


def release_archive() -> None:
    """Give back the place ``try_archive`` took."""
    _archives.release()


def zip_stream(folder: Path, root_name: str) -> Iterator[bytes]:
    """A zip archive of *folder*, as it is written (``web.zip_archive``)."""
    archive = ZipArchive(root_name)
    stack = [(folder, "")]
    while stack:
        here, rel = stack.pop()
        try:
            archive.folder(rel, os.lstat(here).st_mtime)
            with os.scandir(here) as found:
                children = sorted(found, key=lambda e: e.name)
        except OSError as exc:
            archive.leave_out(f"{rel}/" if rel else "", exc.strerror or str(exc))
            continue
        subfolders = []
        for child in children:
            path = f"{rel}/{child.name}" if rel else child.name
            try:
                kind = kind_of(child.stat(follow_symlinks=False))
            except OSError as exc:
                archive.leave_out(path, exc.strerror or str(exc))
                continue
            if kind == "dir":
                subfolders.append((Path(child.path), path))
            elif kind == "link":
                archive.leave_out_link(path, _link(child.path))
            elif kind == "other":
                archive.leave_out_other(path)
            else:
                yield from _add_file(archive, Path(child.path), path)
        stack.extend(reversed(subfolders))
    yield archive.end()


def _link(path: str) -> str:
    try:
        return os.readlink(path)
    except OSError:
        return "?"


def _add_file(archive: ZipArchive, place: Path, path: str) -> Iterator[bytes]:
    try:
        src = open_file(place)
    except (OSError, NotInSnapshot) as exc:
        archive.leave_out(path, getattr(exc, "strerror", None) or _("cannot be read"))
        return
    with src:
        st = os.fstat(src.fileno())
        yield from archive.file(path, st.st_mode, st.st_size, st.st_mtime, src)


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
