"""A folder of a snapshot as a page shows it, of the local store or the remote one
(``templates/web/_folder.html``), and the headers of a download from it."""

import mimetypes
import re
from collections.abc import Callable
from urllib.parse import quote

from werkzeug.datastructures import Headers

from backup_server.snapshot_entries import Entry, NotInSnapshot, split_path
from web.clock import show_unix
from web.dashboard_data import format_bytes
from web.zip_archive import as_text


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
    asked = can_be_asked(e.name)
    return {
        "name": as_text(e.name), "kind": e.kind, "readable": e.readable,
        "target": as_text(e.target) if e.target is not None else None,
        # None when no address can name it: it only goes along with its folder
        "path": path if asked else None,
        "url": url(path) if asked and e.kind == "dir" else None,
        "size": format_bytes(e.size) if e.size is not None else "",
        "mtime": show_unix(e.mtime),
    }


def can_be_asked(path: str) -> bool:
    """Whether an address can name a path in a snapshot: not with a name that is not UTF-8, or that
    ``split_path`` refuses."""
    try:
        split_path(path)
    except NotInSnapshot:
        return False
    return as_text(path) == path


def download_name(name: str) -> str:
    """The name for a download: a line break and the like cannot be in a header."""
    return re.sub(r"[\x00-\x1f\x7f]", "_", name)


def download_headers(name: str) -> Headers:
    """What tells the browser to save it under *name*."""
    headers = Headers()
    name = download_name(name)
    # A header holds ASCII: another name goes in the form that browsers have for it
    how = {"filename": name} if name.isascii() else {
        "filename": name.encode("ascii", "replace").decode().replace("?", "_"),
        "filename*": f"UTF-8''{quote(name, safe='')}"}
    headers.add("Content-Disposition", "attachment", **how)
    headers["Content-Type"] = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return headers
