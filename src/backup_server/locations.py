"""Whether one folder of the configuration lies within another.

A source that has a store in it, such as ``/srv`` with the snapshots in ``/srv/backups``, would
copy the snapshots of before with every backup, and the store would grow ever faster.
``store_excludes`` leaves the stores out.
"""

import os
import posixpath
import re

from .dumps import rsync_literal

# A folder on another machine: user@host:/path
_REMOTE_RE = re.compile(r"^[^@]+@(?P<host>[^:]+):(?P<dir>.+)$")


def within(inner: str, outer: str) -> str | None:
    """The path of the folder *inner* from the folder *outer*: "" when they are the same, None
    when it does not lie in it. Each is a folder on this machine or ``user@host:/path``; two
    names of one machine are not known to be the same."""
    (inner_host, inner), (outer_host, outer) = _place(inner), _place(outer)
    if inner_host != outer_host:
        return None
    if inner == outer:
        return ""
    prefix = outer.rstrip("/") + "/"
    return inner[len(prefix):] if inner.startswith(prefix) else None


def _place(location: str) -> tuple[str | None, str]:
    """The host of a location, None for this machine, and its path. On this machine without
    links, as rsync does not follow those within the source."""
    if match := _REMOTE_RE.match(location):
        return match["host"].lower(), posixpath.normpath(match["dir"])
    return None, os.path.realpath(location)


def store_excludes(source: str, stores: list[str]) -> list[str]:
    """What the backup of *source* leaves out by itself, as rsync patterns from the source's
    root: the *stores* that lie in it."""
    return [f"/{rsync_literal(path)}/" for store in stores
            if store and (path := within(store, source))]


def own_snapshots(source: str, name: str, stores: list[str]) -> bool:
    """Whether *source* is a store, or the folder that the task *name* has in one."""
    return any(store and (within(source, store) == "" or
                          within(source, f"{store.rstrip('/')}/{name}") is not None)
               for store in stores)
