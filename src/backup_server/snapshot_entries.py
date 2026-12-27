"""What is in a folder of a snapshot, as a page shows it, and which paths may be asked for: the
same for the local store (``web.snapshot_browser``) and the remote one (``remote_snapshots``).
"""

from collections.abc import Iterable
from dataclasses import dataclass

#: A folder shows at most this many entries; the page says how many there are
MAX_ENTRIES = 5000


class NotInSnapshot(Exception):
    """The path does not name something in the snapshot that may be shown."""


@dataclass(frozen=True)
class Entry:
    """A file, folder or link in a snapshot folder; a link is not followed."""

    name: str
    kind: str          # "dir", "file", "link" or "other"
    size: int | None   # bytes, for a file
    mtime: float
    readable: bool
    target: str | None = None  # where a link points, as text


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


def as_shown(entries: Iterable[Entry]) -> tuple[list[Entry], int]:
    """Folders first, then by name, at most ``MAX_ENTRIES``; and how many there are in all."""
    found = sorted(entries, key=lambda e: (e.kind != "dir", e.name.casefold(), e.name))
    return found[:MAX_ENTRIES], len(found)
