"""Look in the snapshots of the remote store for a page (``backup_server.remote_snapshots``).

Each look holds one of the web app's threads until the other machine answers or its time is up.
So only ``MAX_LOOKS`` go on at a time, and a page that asks for something else stops the look it
no longer waits for.
"""

import threading
from collections.abc import Callable
from pathlib import Path

from flask import current_app

from backup_server import remote_snapshots
from backup_server.remote_snapshots import CannotLook, Snapshots
from backup_server.snapshot_entries import Entry, NotInSnapshot
from backup_server.stop import Stopped, StopSignal
from web.i18n import _
from web.messages import stored
from web.snapshot_stores import remote_store

MAX_LOOKS = 3
#: How many seconds a look waits for one that was stopped to give back its place
_WAIT = 2.0

_places = threading.BoundedSemaphore(MAX_LOOKS)
_going: dict[str, StopSignal] = {}
_lock = threading.Lock()


class NoLook(Exception):
    """There is nothing to show: the text says why, in the language of the page, and ``status``
    is that of the answer."""

    def __init__(self, text: str, status: int) -> None:
        super().__init__(text)
        self.status = status


def snapshots(task: str, page: str) -> Snapshots:
    """The snapshots of a task there. *page* names the open page that asks, any text; ``NoLook``
    when it cannot."""
    return _look(page, lambda *how: remote_snapshots.snapshots(remote_store(), task, *how))


def folder(task: str, snapshot: str, path: str, page: str) -> tuple[list[Entry], int]:
    """What is in a folder of a snapshot there; the rest is as for ``snapshots()``."""
    return _look(page, lambda *how: remote_snapshots.folder(remote_store(), task, snapshot, path,
                                                            *how))


def _look[Found](page: str, look: Callable[[Path | None, StopSignal], Found]) -> Found:
    ssh_config = Path(current_app.config["SSH_CONFIG_PATH"])
    stop = StopSignal()
    with _lock:
        before = _going.get(page)
        _going[page] = stop
    if before:
        before.stop()
    try:
        if not _places.acquire(timeout=_WAIT):
            raise NoLook(_("Other pages are looking on the remote store already; try again when "
                           "they have finished."), 429)
        try:
            return look(ssh_config if ssh_config.is_file() else None, stop)
        finally:
            _places.release()
    except CannotLook as exc:
        raise NoLook(_("Could not look on the remote store: %(error)s", error=stored(str(exc))),
                     502) from exc
    except PermissionError as exc:
        raise NoLook(_("The login of the remote store may not read this folder."), 403) from exc
    except NotInSnapshot as exc:
        raise NoLook(_("This folder is not on the remote store, or no longer."), 404) from exc
    except Stopped as exc:
        raise NoLook(_("Stopped: the page asked for something else."), 409) from exc
    finally:
        with _lock:
            if _going.get(page) is stop:
                del _going[page]
