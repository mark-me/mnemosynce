"""Tests for the run history read by the dashboard."""

from pathlib import Path

import pytest

from backup_server.database import LogDB
from tests.helpers import make_step, make_task_status
from tests.test_database import _old_schema_db
from web.dashboard_data import format_duration, get_task_durations, get_task_history


def test_history_keeps_skip_reason(tmp_path: Path):
    """A skipped step carries its reason into the history, so the page can show
    it as skipped instead of failed."""
    file_db = tmp_path / "log.db"
    skipped = make_step("sync", False)
    skipped["skip_reason"] = "Remote host unreachable"
    status = make_task_status(name="t", success=False, steps=[make_step("backup", True), skipped])
    with LogDB(str(file_db)) as db:
        db.add_task_run(status)

    [run] = get_task_history(file_db)
    reasons = {s["step"]: s["skip_reason"] for s in run["steps"]}
    assert reasons == {"backup": None, "sync": "Remote host unreachable"}


def test_history_reads_database_without_skip_reason(tmp_path: Path):
    """A log.db not yet migrated still shows its history."""
    import sqlite3

    file_db = tmp_path / "log.db"
    _old_schema_db(file_db)
    conn = sqlite3.connect(file_db)
    conn.execute(
        "INSERT INTO task_run VALUES ('old', 1, 2, 1, 'backup', 1, 2, 1, '/a/', '/b/', '00:00:01')"
    )
    conn.commit()
    conn.close()

    [run] = get_task_history(file_db)
    assert run["steps"][0]["skip_reason"] is None


# --- usual duration ----------------------------------------------------------


def _run(db: LogDB, name: str, start: float, total: float, success: bool = True,
         backup: float = 1.0) -> None:
    steps = [
        {"step": "backup", "dir_from": "/s", "dir_to": "/d", "success": success,
         "dt_start": start, "dt_end": start + backup, "time_elapsed": ""},
        {"step": "sync", "dir_from": "/d", "dir_to": "/r", "success": success,
         "dt_start": start + backup, "dt_end": start + total, "time_elapsed": ""},
    ]
    db.add_task_run({"name": name, "success": success, "dt_task_start": start,
                     "dt_task_end": start + total, "steps": steps})


def test_task_duration_is_median_of_recent_successful_runs(tmp_path: Path):
    file_db = tmp_path / "log.db"
    with LogDB(str(file_db)) as db:
        _run(db, "a", 100, 9999)                 # older than the last five
        for i, total in enumerate((60, 120, 180, 240), start=1):
            _run(db, "a", 1000 * i, total, backup=total / 2)
        _run(db, "a", 4500, 7000, success=False)  # failed: left out
        _run(db, "a", 5000, 3600, backup=30)     # one slow run barely moves a median
        _run(db, "b", 100, 50, success=False)    # never succeeded: no duration

    durations = get_task_durations(file_db)
    assert set(durations) == {"a"}
    assert durations["a"]["total"] == 180
    assert durations["a"]["steps"]["backup"] == 60
    assert "retention" not in durations["a"]["steps"]


def test_task_durations_without_history(tmp_path: Path):
    assert get_task_durations(tmp_path / "missing.db") == {}


@pytest.mark.parametrize("secs, text", [
    (None, "—"), (0.4, "0 s"), (59, "59 s"), (60, "1 min"), (89, "1 min"),
    (3599, "1 h 0 min"), (3600, "1 h 0 min"), (5 * 3600 + 25 * 60, "5 h 25 min"),
])
def test_format_duration(secs, text):
    assert format_duration(secs) == text


def test_task_durations_read_one_snapshot(tmp_path: Path, monkeypatch):
    """Totals and steps come from one connection, in one read transaction."""
    import web.dashboard_data as dashboard_data

    file_db = tmp_path / "log.db"
    with LogDB(str(file_db)) as db:
        _run(db, "a", 100, 60)
    opened = []
    real = dashboard_data._connect
    monkeypatch.setattr(dashboard_data, "_connect", lambda p: opened.append(p) or real(p))
    assert get_task_durations(file_db)["a"]["steps"]["sync"] == 59
    assert len(opened) == 1
