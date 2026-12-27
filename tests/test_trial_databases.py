"""The SQLite databases in a trial of a restore: which are found, what is said of one that is not
sound, and that the snapshot stays as it is (#441)."""

import os
import shutil
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest

from backup_server import sqlite_trial, trial
from backup_server.dumps import sqlite_copies
from backup_server.language import speaking
from backup_server.messages import translated
from backup_server.sqlite_trial import CannotTry, look
from backup_server.stop import Stopped, StopSignal
from tests.test_remote_restore import _ssh, as_root
from tests.test_trial import DAY, Stores

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")


def _database(file: Path, *statements: str, rows: int = 2000) -> bytes:
    """What a database with one table holds, or with what *statements* make."""
    file.unlink(missing_ok=True)
    with closing(sqlite3.connect(file, isolation_level=None)) as db:
        if statements:
            for statement in statements:
                db.execute(statement)
        else:
            db.execute("BEGIN")
            db.execute("CREATE TABLE notes (text)")
            db.execute("CREATE INDEX by_text ON notes (text)")
            db.executemany("INSERT INTO notes VALUES (?)", ((f"note {n}",) for n in range(rows)))
            db.execute("COMMIT")
    return file.read_bytes()


def _damage(data: bytes) -> bytes:
    """A database with pages in the middle written over."""
    return data[:8192] + b"\x55" * 8192 + data[16384:]


def _put(stores: Stores, name: str, data: bytes) -> None:
    for side in (stores.here, stores.there):
        (side / name).parent.mkdir(parents=True, exist_ok=True)
        (side / name).write_bytes(data)
        os.utime(side / name, (1_700_000_000, 1_700_000_000))


def _states(status: dict) -> dict[str, str]:
    return {one["path"]: one["state"] for one in status["databases"]}


@pytest.fixture(params=["here", "over ssh"])
def stores(request, tmp_path, monkeypatch):
    _ssh(tmp_path, monkeypatch)
    return Stores(tmp_path, request.param != "here")


@pytest.fixture()
def away(tmp_path, monkeypatch):
    _ssh(tmp_path, monkeypatch)
    return Stores(tmp_path, True)


@pytest.fixture()
def sound(tmp_path) -> bytes:
    return _database(tmp_path / "made.db")


# --- sound, damaged, empty ----------------------------------------------------------------


def test_a_sound_database(stores, sound):
    stores.fill({"letter.txt": "a letter"})
    _put(stores, "data/it's an app.sqlite3", sound)
    status = stores.run()
    assert status["success"] and status["files"] == 1 and status["paths"] == ["letter.txt"]
    [one] = status["databases"]
    assert one == {"path": "data/it's an app.sqlite3", "own": False, "size": len(sound),
                   "here": False, "state": "sound", "tables": 1, "message": one["message"]}
    assert one["message"].startswith("data/it's an app.sqlite3 opens and is sound: 1 table, ")
    assert status["message"] == (f"1 file came back from snapshot {DAY}, the same as here; "
                                 "1 database: 1 sound")


def test_only_databases(stores, sound):
    _put(stores, "a.db", sound)
    _put(stores, "b.db", sound)
    status = stores.run()
    assert status["success"] and not status["nothing"]
    assert status["message"] == f"Tried snapshot {DAY}: 2 databases: 2 sound"


@pytest.mark.parametrize("harm", [
    _damage, lambda data: data[:len(data) // 2], lambda data: data[:50],
    lambda data: data[:16] + b"z" * 9000,
], ids=["pages", "half", "beginning", "header"])
def test_a_damaged_database(stores, sound, harm):
    """Damaged before the backup, so it is the same on both sides."""
    stores.fill({"letter.txt": "a letter"})
    _put(stores, "app.db", harm(sound))
    status = stores.run()
    assert not status["success"] and status["completed"] and status["faults"] == 1
    assert _states(status) == {"app.db": "damaged"} and not status["differences"]
    assert "app.db is damaged: " in status["databases"][0]["message"]
    assert "let the task make a copy" in status["databases"][0]["message"]
    assert status["message"].endswith("the same as here; 1 database: 1 damaged")


def test_an_index_that_misses_a_row(away, tmp_path):
    """It opens and each page is well: only the check of SQLite finds it."""
    _put(away, "app.db", _database(
        tmp_path / "made.db", "CREATE TABLE t (a, b)", "INSERT INTO t VALUES (1, 2)",
        "CREATE INDEX i ON t (a)", "PRAGMA writable_schema = ON",
        "UPDATE sqlite_master SET sql = 'CREATE INDEX i ON t (b)' WHERE name = 'i'"))
    [one] = away.run()["databases"]
    assert one["state"] == "damaged" and "missing from index i" in one["message"]


def test_an_empty_database(stores, tmp_path):
    _put(stores, "app.db", _database(tmp_path / "made.db", "CREATE TABLE t (a)", "DROP TABLE t"))
    _put(stores, "dumps/own", b"")
    status = stores.run(copies=["dumps/own"])
    assert not status["success"] and status["faults"] == 2
    assert _states(status) == {"app.db": "empty", "dumps/own": "empty"}
    own, other = status["databases"]
    assert "The task makes this copy" in own["message"] and "Leave it out" in other["message"]


# --- which files -----------------------------------------------------------------------------


def test_what_is_a_database(away, sound):
    """By its name and how it begins; a copy the task makes whatever its name."""
    away.fill({"Thumbs.db": "of something else", "empty.db": "", "old.db-wal": "of nothing"})
    _put(away, "no name of one", sound)
    _put(away, "dumps/own copy", sound)
    status = away.run(copies=["dumps/own copy"])
    assert _states(status) == {"dumps/own copy": "sound"}
    assert set(status["paths"]) == {"Thumbs.db", "empty.db", "old.db-wal", "no name of one"}


def test_a_copy_that_is_not_in_the_snapshot(away):
    """Such as with settings that are newer than the snapshot."""
    away.fill({"letter.txt": "a letter", "dumps/app.db-wal": "what is left of one"})
    status = away.run(copies=["dumps/app.db"])
    assert status["success"] and _states(status) == {"dumps/app.db": "untried"}
    assert status["databases"][0]["message"].endswith(f"it is not in snapshot {DAY}")
    assert status["message"].endswith("; 1 database: 1 untried")


def test_the_copies_of_a_task():
    task = {"name": "t", "dir_source": "me@nas:/srv/app/", "before_backup": [
        "make something", {"sqlite": {"file": "/srv/app/app.db"}}, {"postgres": {"database": "x"}},
        {"sqlite": {"file": "/srv/app/b.db", "to": "copies/"}}]}
    assert sqlite_copies(task) == ["dumps/app.db", "copies/b.db"]
    assert sqlite_copies({"name": "t", "dir_source": "/srv"}) == []
    assert sqlite_copies({**task, "before_backup": "make something"}) == []


# --- what is written next to it ------------------------------------------------------------------


def _while_in_use(folder: Path) -> dict[str, bytes]:
    """A database as it is copied while an app has it open, with its last change in the -wal."""
    file = folder / "app.db"
    with closing(sqlite3.connect(file, isolation_level=None)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA wal_autocheckpoint = 0")
        db.execute("CREATE TABLE first (a)")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.execute("CREATE TABLE second (a)")
        return {name: (folder / name).read_bytes() for name in ("app.db", "app.db-wal")}


def test_the_changes_in_a_wal_file(stores, tmp_path):
    for name, data in _while_in_use(tmp_path).items():
        _put(stores, name, data)
    [one] = stores.run()["databases"]  # which also holds both stores to be the same afterwards
    assert (one["path"], one["state"], one["tables"]) == ("app.db", "sound", 2)


def test_a_wal_file_that_is_not_the_same(away, tmp_path):
    for name, data in _while_in_use(tmp_path).items():
        _put(away, name, data)
    (away.there / "app.db-wal").unlink()
    status = away.run()
    assert _states(status) == {"app.db": "missing"} and status["faults"] == 1
    assert status["databases"][0]["message"] == "app.db-wal is missing on the remote store"


def _half_a_write(folder: Path) -> dict[str, bytes]:
    """A database as it is copied halfway through a write, with its journal."""
    file = folder / "app.db"
    _database(file)
    with closing(sqlite3.connect(file, isolation_level=None)) as db:
        db.execute("PRAGMA cache_size = 2")
        db.execute("BEGIN")
        db.execute("UPDATE notes SET text = text || ' and a good deal more'")
        return {name: (folder / name).read_bytes() for name in ("app.db", "app.db-journal")}


def test_a_journal_comes_along(away, tmp_path):
    """Without it the database is damaged; a restore of the folder has it too."""
    files = _half_a_write(tmp_path)
    for name, data in files.items():
        _put(away, name, data)
    assert _states(away.run()) == {"app.db": "sound"}
    for side in (away.here, away.there):
        (side / "app.db-journal").unlink()
    assert _states(away.run()) == {"app.db": "damaged"}


def test_a_journal_that_names_another_file(away, tmp_path, sound):
    """SQLite looks for that file where the app has it, and can remove it."""
    _put(away, "app.db", sound)
    _put(away, "app.db-journal", b"x" * 600 + bytes.fromhex("d9d505f920a163d7"))
    status = away.run()
    assert status["success"] and _states(status) == {"app.db": "untried"}


def test_a_folder_that_is_a_link_on_the_remote_store(stores, tmp_path):
    """The database is never opened through it, in the snapshot here."""
    for name, data in _while_in_use(tmp_path).items():
        _put(stores, f"data/{name}", data)
    shutil.rmtree(stores.there / "data")
    (stores.there / "data").symlink_to(stores.here / "data")
    stores.run()


# --- what did not come back as it is here ---------------------------------------------------------


def test_a_database_that_differs(stores, sound):
    for name in ("a.db", "b.db", "c.db"):
        _put(stores, name, sound)
    (stores.there / "a.db").write_bytes(_damage(sound))
    (stores.there / "b.db").unlink()
    if not as_root:
        (stores.there / "c.db").chmod(0)
    status = stores.run()
    assert _states(status) == {"a.db": "different", "b.db": "missing",
                               "c.db": "sound" if as_root else "unreadable"}
    assert not status["success"] and status["faults"] == (2 if as_root else 3)


# --- too large, no room, and what else cannot be tried -----------------------------------------


def test_too_large_to_fetch(stores, sound, monkeypatch):
    """The copy the task makes goes first, though it is not the smallest."""
    monkeypatch.setattr(trial, "MAX_DATABASES", len(sound) + 10)
    _put(stores, "dumps/own.db", sound)
    _put(stores, "a.db", sound)
    (stores.there / "a.db").write_bytes(b"")  # so it can only come from here
    status = stores.run(copies=["dumps/own.db"])
    assert status["success"]
    assert [(one["path"], one["here"]) for one in status["databases"]] == [
        ("dumps/own.db", False), ("a.db", True)]
    assert "too large to fetch" in status["databases"][1]["message"]


def test_a_large_one_with_a_wal_file(away, tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "MAX_DATABASES", 10)
    for name, data in _while_in_use(tmp_path).items():
        _put(away, f"data/{name}", data)
    [one] = away.run()["databases"]
    assert one["here"] and one["tables"] == 2


@pytest.mark.parametrize("most", [10, 10**9], ids=["from here", "fetched"])
def test_no_room_for_it(away, sound, monkeypatch, most):
    """The files are tried all the same."""
    monkeypatch.setattr(trial, "MAX_DATABASES", most)
    monkeypatch.setattr(trial, "room_free", lambda _folder: 20_000)
    away.fill({"letter.txt": "a letter"})
    _put(away, "app.db", sound)
    status = away.run()
    assert status["success"] and status["files"] == 1
    assert _states(status) == {"app.db": "untried"}
    assert "too little room for it on this server" in status["databases"][0]["message"]


def test_one_that_needs_an_extension(away, tmp_path):
    file = tmp_path / "made.db"
    with closing(sqlite3.connect(file, isolation_level=None)) as db:
        db.create_collation("of_the_app", lambda a, b: (a > b) - (a < b))
        db.execute("CREATE TABLE t (a TEXT COLLATE of_the_app)")
        db.execute("CREATE INDEX i ON t (a)")
        db.execute("INSERT INTO t VALUES ('a')")
    _put(away, "app.db", file.read_bytes())
    status = away.run()
    assert status["success"] and _states(status) == {"app.db": "untried"}
    assert status["databases"][0]["message"] == (
        "app.db could not be tried: no such collation sequence: of_the_app")


# --- stopping -----------------------------------------------------------------------------------


def test_stopping_while_sqlite_checks(tmp_path):
    _database(tmp_path / "app.db", rows=300_000)
    stop = StopSignal()
    threading.Timer(0.02, stop.stop).start()
    with pytest.raises(Stopped):
        while True:  # a fast machine is done before it is asked
            look(tmp_path / "app.db", stop)


def test_a_trial_that_is_stopped_at_a_database(away, sound, monkeypatch):
    _put(away, "app.db", sound)
    one = away.trial()

    def stopped(_copy, stop):
        one.stop()
        stop.check()

    monkeypatch.setattr(trial, "look", stopped)
    status = one.run()
    assert status["stopped"] and not status["faults"] and status["databases"] == []


def test_other_errors_are_no_damage(tmp_path):
    (tmp_path / "app.db").mkdir()
    with pytest.raises(CannotTry, match="unable to open"):
        look(tmp_path / "app.db", StopSignal())


# --- in Dutch -------------------------------------------------------------------------------------


@pytest.mark.parametrize("state", [
    sqlite_trial.SOUND, sqlite_trial.DAMAGED, sqlite_trial.EMPTY, sqlite_trial.UNTRIED,
    "different", "missing", "unreadable"])
@pytest.mark.parametrize("own", [True, False])
def test_each_is_in_dutch(state, own):
    one = sqlite_trial.Database("app.db", own, {"app.db": 4_000_000}, here=own)
    one.became(state, 25, "it is not in snapshot 2026-12-26")
    with speaking("nl"):
        shown = translated(one.message)
        assert shown != one.message and "snapshot 2026-12-26" not in shown.split("niet in")[0]
        assert translated(f"Tried snapshot {DAY}: 3 databases: 3 {state}") == \
            f"Snapshot {DAY} geprobeerd: 3 databases: 3 " + {
                "sound": "in orde", "damaged": "beschadigd", "empty": "leeg",
                "untried": "niet geprobeerd", "different": "anders", "missing": "ontbrekend",
                "unreadable": "niet leesbaar"}[state]
