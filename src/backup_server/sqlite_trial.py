"""Whether an SQLite database works: which files of a snapshot are one, and what SQLite says of a
copy.

Opening a database can write to it and to the files next to it, and a file in a snapshot is shared
with the earlier ones. So ``look()`` is only ever given a copy, in a folder that is removed
afterwards; ``trial`` makes that copy.
"""

import os
import sqlite3
from collections.abc import Collection
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from .check import DAMAGED, DIFFERENT, MISSING, UNREADABLE, size_text
from .recognise import begins_as_sqlite, has_sqlite_name
from .stop import StopSignal

#: What became of a database, next to ``DAMAGED`` and what any file can be: ``DIFFERENT``,
#: ``MISSING`` and ``UNREADABLE``
SOUND = "sound"
EMPTY = "empty"
#: It could not be tried, which is no failure
UNTRIED = "untried"
#: What makes a trial fail
FAILED = (DAMAGED, EMPTY, DIFFERENT, MISSING, UNREADABLE)

#: The files next to a database that hold changes to it: they are part of it
_WITH_CHANGES = ("-wal", "-journal")
#: How a journal ends that names another file, of a write to several databases at once
_NAMES_ANOTHER = bytes.fromhex("d9d505f920a163d7")
#: How often SQLite looks whether to stop, in steps of its own
_LOOK_EVERY = 10_000

_OF_THE_TASK = "The task makes this copy: look at the database of the app itself."
_OF_THE_SOURCE = ("This can happen when a database is copied while its app uses it: let the task "
                  "make a copy of it before the backup, or leave it out if it does not matter.")


class CannotTry(Exception):
    """A database could not be tried; the text says why."""


@dataclass
class Database:
    """An SQLite database in a snapshot, and what became of it."""

    #: Its path in the snapshot
    path: str
    #: Whether the task made it, with its settings for SQLite
    own: bool = False
    #: Its file and those with changes to it, each with its size
    parts: dict[str, int] = field(default_factory=dict)
    #: Whether the snapshot here was tried, as it is too large to fetch
    here: bool = False
    state: str = UNTRIED
    tables: int = 0
    message: str = ""

    @property
    def size(self) -> int:
        return sum(self.parts.values())

    @property
    def failed(self) -> bool:
        return self.state in FAILED

    def as_dict(self) -> dict:
        return {"path": printable(self.path), "own": self.own, "size": self.size,
                "here": self.here, "state": self.state, "tables": self.tables,
                "message": self.message}

    def became(self, state: str, tables: int = 0, said: str = "", of: str = "") -> None:
        """Write down what became of it.

        Args:
            said: What SQLite said, or why it could not be tried.
            of: Which of its files it is about, when that is not the database itself.
        """
        self.state, self.tables = state, tables
        name = printable(of or self.path)
        advice = _OF_THE_TASK if self.own else _OF_THE_SOURCE
        sound = (f"{name} opens and is sound: {tables} table{'' if tables == 1 else 's'}, "
                 f"{size_text(self.size)}")
        if self.here:
            sound += ". It is too large to fetch, so the one in the snapshot here was tried"
        self.message = {
            SOUND: sound,
            DAMAGED: f"{name} is damaged: {said}. {advice}",
            EMPTY: f"{name} is an empty database, without a table. "
                   + (advice if self.own else "Leave it out if it does not matter."),
            UNTRIED: f"{name} could not be tried: {said}",
            DIFFERENT: f"{name} is not the same on the remote store as here",
            MISSING: f"{name} is missing on the remote store",
            UNREADABLE: f"{name} could not be read",
        }[state]


def printable(path: str) -> str:
    """A path as text that can be stored, also with bytes in it that are not UTF-8."""
    return os.fsencode(path).decode("utf-8", "replace")


def database_of(snapshot: Path, path: str, copies: Collection[str]) -> str | None:
    """The database that a file of a snapshot is, or holds changes to; None for another file.

    Args:
        copies: The copies the task makes, which are databases whatever their name.
    """
    for end in ("", *_WITH_CHANGES):
        if path.endswith(end):
            base = path.removesuffix(end)
            if base in copies or has_sqlite_name(base) and begins_as_sqlite(snapshot / base):
                return base
    return None


def look(copy: Path, stop: StopSignal) -> tuple[str, int, str]:
    """Open a copy of a database, and have SQLite check it.

    Returns:
        ``SOUND``, ``DAMAGED`` or ``EMPTY``, how many tables it has, and what SQLite found.

    Raises:
        CannotTry: It needs something that is not here, such as an extension.
        Stopped: It was asked to stop.
    """
    if _names_another(Path(f"{copy}-journal")):
        raise CannotTry("it was copied during a write to several databases at once")
    try:
        with closing(sqlite3.connect(copy, isolation_level=None)) as db:
            db.set_progress_handler(lambda: stop.asked, _LOOK_EVERY)
            tables = db.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table' "
                                "AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'").fetchone()[0]
            found = db.execute("PRAGMA integrity_check(1)").fetchone()[0]
    except sqlite3.Error as exc:
        stop.check()
        # The last byte is the kind of error, the others say more of it
        kind = getattr(exc, "sqlite_errorcode", 0) & 0xFF
        if kind in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            return DAMAGED, 0, _one_line(str(exc))
        raise CannotTry(_one_line(str(exc))) from exc
    if found != "ok":
        return DAMAGED, tables, _one_line(found)
    return (SOUND if tables else EMPTY), tables, ""


def _names_another(journal: Path) -> bool:
    """Whether a journal names a file of another database: SQLite would look for that where the
    app has it, and could remove it there."""
    try:
        with open(journal, "rb") as file:
            file.seek(-len(_NAMES_ANOTHER), os.SEEK_END)
            return file.read() == _NAMES_ANOTHER
    except OSError:  # there is none, or it is shorter
        return False


def _one_line(said: str) -> str:
    """What SQLite said, without the line that only names the database."""
    lines = [line.strip() for line in said.splitlines() if not line.startswith("***")]
    return " ".join(filter(None, lines)).rstrip(".") or said.strip()
