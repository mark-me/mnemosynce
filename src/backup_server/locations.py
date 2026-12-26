"""Whether one folder of the configuration lies within another.

A source that has a store in it, such as ``/srv`` with the snapshots in ``/srv/backups``, would
copy the snapshots of before with every backup, and the store would grow ever faster.
``store_excludes`` leaves the stores out.
"""

import os
import posixpath
import re
from pathlib import Path

from .dumps import rsync_literal
from .remote import remote

# What is mounted where, on Linux
MOUNTS = Path("/proc/self/mountinfo")


def places(inner: str, outer: str) -> list[str]:
    """Where the folder *inner* is found in the folder *outer*, as paths from there: "" when they
    are the same, none when it does not lie in it. Each is a folder on this machine or
    ``user@host:/path``; two names of one machine are not known to be the same.

    On this machine also under another path, as in Docker with ``/srv`` mounted as ``/source``
    and ``/srv/backups`` as ``/backups``.
    """
    (inner_host, inner), (outer_host, outer) = _place(inner), _place(outer)
    if inner_host != outer_host:
        return []
    paths = [inner] if inner_host else [inner, *_other_paths(inner)]
    found = (_below(path, outer) for path in paths)
    return list(dict.fromkeys(path for path in found if path is not None))


def _below(path: str, folder: str) -> str | None:
    """The rest of *path* from *folder*: "" when they are the same, None when it is not in it."""
    if path == folder:
        return ""
    if folder == ".":  # the home folder on another machine, with a path that starts there
        return None if path.startswith(("/", "../", "~")) or path == ".." else path
    prefix = folder.rstrip("/") + "/"
    return path[len(prefix):] if path.startswith(prefix) else None


def _place(location: str) -> tuple[str | None, str]:
    """The host of a location, None for this machine, and its path. On this machine without
    links, as rsync does not follow those within the source."""
    if there := remote(location):
        return there.host.lower(), posixpath.normpath(there.path)
    return None, os.path.realpath(location)


def _other_paths(folder: str) -> list[str]:
    """The other paths of *folder*, when a part of its disk is mounted in more than one place.
    Each is looked at, as another mount can lie over it: what is not the same is never given."""
    mounts = _mounts()
    # The mount it is in: the deepest, and of those on one folder the last
    holding = [mount for mount in mounts if _below(folder, mount[2]) is not None]
    if not holding:
        return []
    disk, root, point = max(reversed(holding), key=lambda mount: len(mount[2]))
    on_disk = posixpath.normpath(posixpath.join(root, _below(folder, point)))
    found = []
    for other_disk, other_root, other_point in mounts:
        rest = _below(on_disk, other_root) if other_disk == disk else None
        if rest is None:
            continue
        path = posixpath.normpath(posixpath.join(other_point, rest))
        try:
            if path != folder and os.path.samefile(path, folder):
                found.append(path)
        except OSError:
            continue  # not there, or not readable: rsync does not copy it either
    return found


def _mounts() -> list[tuple[str, str, str]]:
    """The mounts that this process sees: the disk, the folder of that disk that is mounted, and
    where. None on a system that does not list them."""
    try:
        lines = MOUNTS.read_text(encoding="utf-8", errors="surrogateescape").split("\n")
    except OSError:
        return []
    mounts = []
    for line in lines:
        fields = line.split(" ")
        if len(fields) > 4:
            disk, root, point = (_unescaped(field) for field in fields[2:5])
            mounts.append((disk, root, point))
    return mounts


def _unescaped(field: str) -> str:
    """A field of ``MOUNTS``, where a space in a path is written as ``\\040``."""
    return re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), field)


def store_excludes(source: str, stores: list[str]) -> list[str]:
    """What the backup of *source* leaves out by itself, as rsync patterns from the source's
    root: the *stores* that lie in it."""
    return [f"/{rsync_literal(path)}/" for store in stores if store
            for path in places(store, source) if path]


def own_snapshots(source: str, name: str, stores: list[str]) -> bool:
    """Whether *source* is a store, or the folder that the task *name* has in one."""
    return any(store and ("" in places(source, store) or
                          places(source, f"{store.rstrip('/')}/{name}"))
               for store in stores)
