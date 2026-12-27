"""Read a file or a folder of a snapshot on the remote store, while it is sent on.

One ``sh`` script runs there, as for a look (``remote_snapshots``). It says first what it is
about to send. Of a file, ``cat`` then gives the contents, as many bytes as it said. Of a folder,
``tar`` gives all that is in it, which needs no room there or here, and the script ends with a
line of its own: without that line, or without the end of the archive before it, the connection
broke and ``CannotLook`` is raised. So what comes to an end without an error is whole.
"""

import contextlib
import os
import re
import select
import signal
import subprocess
import tarfile
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from .backup_task import what_went_wrong
from .remote import remote, why_not_used
from .remote_snapshots import INTO_TASK, TIME_LIMIT, CannotLook, entry_of, refused
from .retention import SNAPSHOT_RE
from .shell import command
from .snapshot_entries import NotInSnapshot, split_path

#: How many seconds nothing may come once it started, such as from a machine that went off
STALL_LIMIT = 60
CHUNK = 1024 * 1024
_HEAD = b"mnemosynce-sends "
_END_RE = re.compile(rb"\0{1024}mnemosynce-end [0-2]\n")
_END_LENGTH = 1024 + len(b"mnemosynce-end 0\n")

# $3 is the folder with it, the snapshot in front, and $4 its name there; for the snapshot itself
# $3 is empty. A file is opened before it is looked at, so a link that takes its place later is
# not followed. BusyBox has no --hard-dereference: it sends a second name of a file as a link.
_SEND = INTO_TASK + r"""
task=$(here)
if [ -n "$3" ]; then
    cd -- "./$3" 2>/dev/null || {
        if [ -d "./$3" ]; then fail unread; else fail gone; fi
    }
fi
now=$(here)
[ "${now%??}" = "${task%??}${3:+/$3}" ] || fail gone
[ -L "./$4" ] && fail gone
if [ -d "./$4" ]; then
    cd -- "./$4" 2>/dev/null || fail unread
    in=$(here)
    [ "${in%??}" = "${now%??}/$4" ] || fail gone
    [ -r . ] || fail unread
    if tar --help 2>&1 | grep -q -e --hard-dereference; then
        set -- --hard-dereference --quoting-style=literal
    else
        set --
    fi
    echo 'mnemosynce-sends folder'
    tar "$@" -cf - .
    code=$?
    # 1 and 2 are also for a file that it could not read, which it names
    [ "$code" -le 2 ] || exit "$code"
    echo "mnemosynce-end $code"
elif [ -f "./$4" ]; then
    [ -r "./$4" ] || fail unread
    exec 3<"./$4" || fail unread
    [ -L "./$4" ] && fail gone
    line=$(rsync --list-only -8 "./$4") || exit
    printf 'mnemosynce-sends %s\n' "$line"
    cat <&3
else
    fail gone
fi
"""

# What tar says of a file, as BusyBox and as others do. Not what it says of its own end
_NOT_SENT = [re.compile(pattern) for pattern in (
    r"tar: can't open '(.+)': (.+)",
    r"tar: (\.(?:/.+)?): (Cannot [^:]+: [^:]+)",
    r"tar: (\.(?:/.+)?): ([^:]+)")]


@dataclass
class Member:
    """Something in a folder that is sent."""

    #: Its path in the folder, "" for the folder itself
    path: str
    #: ``dir``, ``file``, ``link``, ``same`` (another name of a file sent before) or ``other``
    kind: str
    mode: int
    size: int
    mtime: float
    #: Of a link where it points, and of ``same`` the path of that file
    target: str = ""
    #: The contents of a file, to read before the next member is asked for
    contents: BinaryIO | None = None


class Download:
    """A file or folder that is being sent; ``close()`` it when done, also halfway."""

    def __init__(self, store: str, task: str, snapshot: str, path: str = "",
                 ssh_config: Path | None = None, timeout: float = TIME_LIMIT) -> None:
        """Start it, and wait until it is known what comes.

        Raises:
            NotInSnapshot: It is not there, or is neither a file nor a folder.
            PermissionError: The login may not read it.
            CannotLook: With the reason.
        """
        if not SNAPSHOT_RE.fullmatch(snapshot):
            raise NotInSnapshot(snapshot)
        *folders, name = [snapshot, *split_path(path)]
        if reason := why_not_used(store):
            raise CannotLook(reason)
        there = remote(store)
        self._said = tempfile.TemporaryFile()
        try:
            self._proc = subprocess.Popen(
                command(there, [there.path if there else store, task, "/".join(folders), name],
                        ssh_config),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._said, bufsize=0,
                start_new_session=True)
        except OSError as exc:
            self._said.close()
            raise CannotLook(f"ssh could not be started: {exc}") from exc
        #: ``file`` or ``folder``
        self.kind = "folder"
        #: Of a file
        self.size = 0
        self.mtime = 0.0
        self._rest = b""      # read already, and not given yet
        self._last = b""      # the end of what was given
        try:
            with contextlib.suppress(BrokenPipeError):   # it ended before: its output says why
                self._proc.stdin.write(_SEND.encode())
                self._proc.stdin.close()
            self._head(store, task, time.monotonic() + timeout, timeout)
        except BaseException:
            self.close()
            raise

    def _head(self, store: str, task: str, until: float, timeout: float) -> None:
        """Read up to the line that says what comes."""
        while True:
            line, found, rest = self._rest.partition(b"\n")
            if found:
                self._rest = rest
                if line.startswith(b"error "):
                    raise refused(line.removeprefix(b"error ").decode(errors="replace"),
                                  store, task)
                if not line.startswith(_HEAD):
                    continue   # said by the login, before the script
                said = line.removeprefix(_HEAD).decode(errors="surrogateescape")
                if said != "folder":
                    entry = entry_of(said)
                    if entry is None or entry.size is None:
                        raise CannotLook("the connection was closed too early")
                    self.kind, self.size, self.mtime = "file", entry.size, entry.mtime
                return
            try:
                more = self._receive(until - time.monotonic())
            except TimeoutError as exc:
                raise CannotLook(f"no answer within {timeout:g} seconds") from exc
            if not more:
                raise self._broken()
            self._rest += more

    def _receive(self, seconds: float) -> bytes:
        """What comes next, b"" at the end; ``TimeoutError`` when nothing does."""
        if not select.select([self._proc.stdout], [], [], max(seconds, 0))[0]:
            raise TimeoutError
        return os.read(self._proc.stdout.fileno(), CHUNK)

    def _broken(self) -> CannotLook:
        try:
            code = self._proc.wait(5)
        except subprocess.TimeoutExpired:
            code = 0
        said = "\n".join(self._errors())
        return CannotLook(what_went_wrong(subprocess.CompletedProcess([], code, "", said))
                          if code else "the connection was closed too early")

    def _errors(self) -> list[str]:
        self._said.seek(0)
        return self._said.read().decode(errors="surrogateescape").splitlines()

    def read(self, size: int = CHUNK) -> bytes:
        """At most *size* bytes of what is sent; b"" at the end, which of a folder must be the
        end that the script gives it."""
        if not self._rest:
            try:
                self._rest = self._receive(STALL_LIMIT)
            except TimeoutError as exc:
                raise CannotLook(f"no answer within {STALL_LIMIT:g} seconds") from exc
            if not self._rest and self.kind == "folder" and not _END_RE.fullmatch(self._last):
                raise self._broken()
        data, self._rest = self._rest[:size], self._rest[size:]
        self._last = (self._last + data)[-_END_LENGTH:] if len(data) < _END_LENGTH \
            else data[-_END_LENGTH:]
        return data

    def contents(self) -> Iterator[bytes]:
        """The contents of a file, as they come."""
        left = self.size
        while left:
            data = self.read(min(left, CHUNK))
            if not data:
                raise self._broken()
            left -= len(data)
            yield data

    def members(self) -> Iterator[Member]:
        """All that is in a folder, as it comes, the folder itself first."""
        try:
            with tarfile.open(fileobj=self, mode="r|", bufsize=CHUNK, encoding="utf-8",
                              errors="surrogateescape") as tar:
                while found := tar.next():
                    tar.members.clear()   # it keeps them all, and there can be millions
                    yield _member(tar, found)
        except tarfile.TarError as exc:
            raise self._broken() from exc
        while self.read():   # up to the end, which says that all came
            pass

    def not_sent(self) -> list[tuple[str, str]]:
        """Once all members came: the path of what ``tar`` could not send, and why."""
        found = []
        for line in self._errors():
            if match := next(filter(None, (one.fullmatch(line) for one in _NOT_SENT)), None):
                found.append((_inside(match[1]), match[2]))
        return found

    def close(self) -> None:
        """End it, there too: what sends there stops when nobody reads any more."""
        if self._proc.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self._proc.pid, signal.SIGKILL)
        self._proc.stdout.close()
        self._proc.wait()
        self._said.close()


def _member(tar: tarfile.TarFile, found: tarfile.TarInfo) -> Member:
    kind = ("dir" if found.isdir() else "file" if found.isreg() else "link" if found.issym()
            else "same" if found.islnk() else "other")
    return Member(
        path=_inside(found.name), kind=kind, mode=found.mode, size=found.size, mtime=found.mtime,
        target=_inside(found.linkname) if kind == "same" else found.linkname,
        contents=tar.extractfile(found) if kind == "file" else None)


def _inside(name: str) -> str:
    """A name in the archive without the ``./`` that each starts with."""
    return "" if name == "." else name.removeprefix("./")
