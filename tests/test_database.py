"""Tests for database.py — all use an in-memory SQLite DB."""
import time

import pytest

from backup_server.database import LogDB
from tests.helpers import make_task_status


def test_creates_tables(db: LogDB):
    cursor = db.db.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='task_run'")
    assert cursor.fetchone() is not None


def test_add_task_run_stores_rows(db: LogDB):
    status = make_task_status(name="photos", success=True)
    db.add_task_run(status)

    cursor = db.db.cursor()
    cursor.execute("SELECT id_task, success_task FROM task_run")
    rows = cursor.fetchall()
    assert len(rows) == 3  # one row per step
    assert all(row[0] == "photos" for row in rows)
    assert all(row[1] == 1 for row in rows)


def test_add_task_run_failed(db: LogDB):
    status = make_task_status(name="docs", success=False)
    db.add_task_run(status)

    cursor = db.db.cursor()
    cursor.execute("SELECT success_task FROM task_run WHERE id_task='docs'")
    assert all(row[0] == 0 for row in cursor.fetchall())


def test_get_tasks_last_success_empty(db: LogDB):
    assert db.get_tasks_last_success() == {}


def test_get_tasks_last_success_returns_latest(db: LogDB):
    now = time.time()
    # Two successful runs for the same task — should return the later one
    early = make_task_status("photos", success=True)
    early["dt_task_start"] = now - 200
    early["dt_task_end"] = now - 100
    for s in early["steps"]:
        s["dt_start"] = now - 200
        s["dt_end"] = now - 100

    late = make_task_status("photos", success=True)
    late["dt_task_start"] = now - 50
    late["dt_task_end"] = now - 10
    for s in late["steps"]:
        s["dt_start"] = now - 50
        s["dt_end"] = now - 10

    db.add_task_run(early)
    db.add_task_run(late)

    result = db.get_tasks_last_success()
    assert "photos" in result
    assert result["photos"] == pytest.approx(late["steps"][0]["dt_start"], rel=1e-3)


def test_get_tasks_last_success_ignores_failed(db: LogDB):
    status = make_task_status("docs", success=False)
    db.add_task_run(status)
    assert db.get_tasks_last_success() == {}


def test_add_task_run_with_paths_containing_quotes(db: LogDB):
    """Parameterised queries must handle paths with single quotes."""
    status = make_task_status(name="it's-a-task", success=True)
    status["steps"][0]["dir_from"] = "/home/user/it's a folder"
    db.add_task_run(status)  # would crash with f-string SQL injection

    cursor = db.db.cursor()
    cursor.execute("SELECT id_task FROM task_run")
    assert cursor.fetchone()[0] == "it's-a-task"


def test_migrates_database_without_skip_reason(tmp_path):
    """A log.db created before skip_reason existed gets the column on open."""
    import sqlite3

    file_db = tmp_path / "log.db"
    old = sqlite3.connect(file_db)
    old.execute(
        """CREATE TABLE task_run
        (id_task TEXT, dt_task_start REAL, dt_task_end REAL, success_task INTEGER,
         id_step TEXT, dt_step_start REAL, dt_step_end REAL, success_step INTEGER,
         dir_from TEXT, dir_to TEXT, time_elapsed TEXT)"""
    )
    old.execute(
        "INSERT INTO task_run VALUES ('old', 1, 2, 1, 'backup', 1, 2, 1, '/a/', '/b/', '00:00:01')"
    )
    old.commit()
    old.close()

    with LogDB(str(file_db)) as db:
        columns = [row[1] for row in db.db.execute("PRAGMA table_info(task_run)")]
        assert "skip_reason" in columns

        db.add_task_run(make_task_status(name="new", success=True))
        rows = db.db.execute("SELECT id_task FROM task_run").fetchall()
        assert ("old",) in rows
        assert ("new",) in rows


def test_opening_twice_keeps_schema(tmp_path):
    """Opening an up-to-date database again does not add or fail on columns."""
    file_db = str(tmp_path / "log.db")
    with LogDB(file_db):
        pass
    with LogDB(file_db) as db:
        columns = [row[1] for row in db.db.execute("PRAGMA table_info(task_run)")]
        assert columns.count("skip_reason") == 1


def _old_schema_db(file_db) -> None:
    """Create a log.db with the task_run table as it was before skip_reason."""
    import sqlite3

    old = sqlite3.connect(file_db)
    old.execute(
        """CREATE TABLE task_run
        (id_task TEXT, dt_task_start REAL, dt_task_end REAL, success_task INTEGER,
         id_step TEXT, dt_step_start REAL, dt_step_end REAL, success_step INTEGER,
         dir_from TEXT, dir_to TEXT, time_elapsed TEXT)"""
    )
    old.commit()
    old.close()


def test_migrate_rechecks_after_another_connection_added_column(tmp_path, monkeypatch):
    """When another connection adds skip_reason between the first check and the
    ALTER TABLE, the migration sees it and does not add it twice."""
    import sqlite3

    file_db = tmp_path / "log.db"
    _old_schema_db(file_db)

    real_has_column = LogDB._has_column
    calls = {"n": 0}

    def stale_first_check(self, table, column):
        calls["n"] += 1
        if calls["n"] == 1:
            other = sqlite3.connect(file_db)
            other.execute("ALTER TABLE task_run ADD COLUMN skip_reason TEXT")
            other.commit()
            other.close()
            return False
        return real_has_column(self, table, column)

    monkeypatch.setattr(LogDB, "_has_column", stale_first_check)
    with LogDB(str(file_db)) as db:
        columns = [row[1] for row in db.db.execute("PRAGMA table_info(task_run)")]
    assert columns.count("skip_reason") == 1


def test_concurrent_opens_of_old_database(tmp_path):
    """Several connections opening the same old database at once all succeed."""
    import threading

    file_db = tmp_path / "log.db"
    _old_schema_db(file_db)
    barrier = threading.Barrier(8)
    errors: list = []

    def open_db():
        barrier.wait()
        try:
            LogDB(str(file_db)).close()
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=open_db) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert errors == []
