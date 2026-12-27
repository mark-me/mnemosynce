"""A folder of a snapshot as a page shows it, of the local store or the remote one
(``templates/web/_folder.html``)."""

from collections.abc import Callable

from backup_server.snapshot_entries import Entry
from web.clock import show_unix
from web.dashboard_data import format_bytes


def as_page(entries: list[Entry], total: int, path: str, url: Callable[[str], str]) -> dict:
    """What the page needs.

    Args:
        entries: What is in the folder, and *total* how much in all (``as_shown()``).
        path: The folder in the snapshot, ``""`` for the snapshot itself.
        url: Gives the address of a folder in the snapshot.
    """
    names = path.split("/") if path else []
    steps = ["/".join(names[:i + 1]) for i in range(len(names))]
    return {
        "path": path, "total": total, "shown": len(entries),
        "crumbs": [{"name": name, "url": url(step)}
                   for name, step in zip(names, steps, strict=True)],
        "entries": [_row(e, f"{path}/{e.name}" if path else e.name, url) for e in entries],
    }


def _row(e: Entry, path: str, url: Callable[[str], str]) -> dict:
    return {
        "name": e.name, "kind": e.kind, "readable": e.readable, "target": e.target, "path": path,
        "url": url(path) if e.kind == "dir" else None,
        "size": format_bytes(e.size) if e.size is not None else "",
        "mtime": show_unix(e.mtime),
    }
