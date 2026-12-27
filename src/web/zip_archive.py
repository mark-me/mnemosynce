"""A zip archive that is written while it is sent, for the download of a folder.

Nothing is copied to a temporary folder, and the download starts at once. The files are stored as
they are, not compressed, so the archive streams at the speed of the disk or the connection. What
cannot go in (a file that may not be read, a link, a special file) is left out and listed in
``NOT-INCLUDED.txt`` at the end of the archive, instead of failing the download.
"""

import stat
import time
import zipfile
from collections.abc import Iterator
from typing import BinaryIO

from web.i18n import _

NOT_INCLUDED = "NOT-INCLUDED.txt"
_CHUNK = 1024 * 1024
# The earliest time a zip archive can hold
_EPOCH = time.mktime((1980, 1, 1, 0, 0, 0, 0, 0, -1))


def as_text(name: str) -> str:
    """The name of a file as text that can be sent: a byte that is not UTF-8 becomes a sign that
    says so."""
    return name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


class _Pipe:
    """A write-only, unseekable stream that keeps what is written until it is taken; ``zipfile``
    writes an archive to it as it goes."""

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


class ZipArchive:
    """An archive with everything in one folder, *root_name*. The paths are those in that folder,
    ``""`` for the folder itself. ``file()`` and ``end()`` give what is to be sent."""

    def __init__(self, root_name: str) -> None:
        self._root = root_name
        self._pipe = _Pipe()
        self._zip = zipfile.ZipFile(self._pipe, "w", zipfile.ZIP_STORED, allowZip64=True)
        self._left_out: list[str] = []

    def _name(self, path: str) -> str:
        return as_text(f"{self._root}/{path}" if path else self._root)

    def folder(self, path: str, mtime: float) -> None:
        info = zipfile.ZipInfo(self._name(path) + "/", _zip_time(mtime))
        info.external_attr = (0o40755 << 16) | 0x10
        self._zip.writestr(info, b"")

    def file(self, path: str, mode: int, size: int, mtime: float,
             contents: BinaryIO) -> Iterator[bytes]:
        info = zipfile.ZipInfo(self._name(path), _zip_time(mtime))
        info.external_attr = (stat.S_IMODE(mode) | stat.S_IFREG) << 16
        info.file_size = size
        with self._zip.open(info, "w") as dest:
            while chunk := contents.read(_CHUNK):
                dest.write(chunk)
                yield self._pipe.take()
        yield self._pipe.take()

    def leave_out(self, path: str, why: str) -> None:
        """Have it listed at the end, with the reason."""
        self._left_out.append(f"{self._name(path)}: {as_text(why)}")

    def leave_out_link(self, path: str, target: str) -> None:
        self.leave_out(path, _("a symbolic link, to %(place)s", place=target))

    def leave_out_other(self, path: str) -> None:
        self.leave_out(path, _("not a regular file"))

    def end(self) -> bytes:
        """The end of the archive, with the list of what was left out."""
        if self._left_out:
            text = _("Left out of this archive:") + "\n\n" + "\n".join(self._left_out) + "\n"
            self._zip.writestr(f"{self._root}/{NOT_INCLUDED}", text)
        self._zip.close()
        return self._pipe.take()


def _zip_time(mtime: float) -> tuple:
    return time.localtime(max(mtime, _EPOCH))[:6]
