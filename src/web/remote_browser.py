"""Look in the snapshots of the remote store for a page (``backup_server.remote_snapshots``), and
download from them (``backup_server.remote_download``).

Each look holds one of the web app's threads until the other machine answers or its time is up.
So only ``MAX_LOOKS`` go on at a time, and a page that asks for something else stops the look it
no longer waits for.
"""

import contextlib
import logging
import secrets
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

from backup_server import remote_snapshots
from backup_server.remote_download import Download
from backup_server.remote_snapshots import CannotLook, Snapshots
from backup_server.restore import Count
from backup_server.snapshot_entries import Entry, NotInSnapshot
from backup_server.stop import Stopped, StopSignal
from web.i18n import _
from web.messages import stored
from web.snapshot_stores import remote_store, ssh_config
from web.zip_archive import ZipArchive

logger = logging.getLogger(__name__)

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


def measure(task: str, snapshot: str, path: str, page: str) -> tuple[str, Count]:
    """Whether *path* is a ``file`` or a ``dir`` there, and how much is in it; the count is not
    ``complete`` when that took too long. The rest is as for ``snapshots()``."""
    return _look(page, lambda *how: remote_snapshots.measure(
        remote_store(), task, snapshot, path, *how, must_count=False))


def download(task: str, snapshot: str, path: str) -> Download:
    """A file or a folder of a snapshot there, of which it is known now what comes. It has a
    place as a look has for as long as that takes. ``NoLook`` when it cannot."""
    return _look(f"download {secrets.token_hex(8)}", lambda config, _stop: Download(
        remote_store(), task, snapshot, path, config))


def file_stream(sent: Download) -> Iterator[bytes]:
    """The contents of a file, as they come. An error breaks the answer off, so the browser shows
    that the download failed."""
    with _logged():
        yield from sent.contents()


def zip_stream(sent: Download, root_name: str) -> Iterator[bytes]:
    """A zip archive of a folder, written as it comes; the rest is as for ``file_stream()``."""
    archive = ZipArchive(root_name)
    with _logged():
        for one in sent.members():
            if one.kind == "dir":
                archive.folder(one.path, one.mtime)
            elif one.kind == "file":
                yield from archive.file(one.path, one.mode, one.size, one.mtime, one.contents)
            elif one.kind == "link":
                archive.leave_out_link(one.path, one.target)
            elif one.kind == "same":
                archive.leave_out(one.path, _("the same file as %(place)s, which is in the archive",
                                              place=one.target))
            else:
                archive.leave_out_other(one.path)
        for path, why in sent.not_sent():
            archive.leave_out(path, why)
    yield archive.end()


@contextlib.contextmanager
def _logged() -> Iterator[None]:
    try:
        yield
    except CannotLook as exc:
        logger.warning("A download from the remote store broke off: %s", exc)
        raise


def _look[Found](page: str, look: Callable[[Path | None, StopSignal], Found]) -> Found:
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
            return look(ssh_config(), stop)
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
