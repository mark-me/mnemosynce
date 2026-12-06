"""Tests for the run history read by the dashboard."""

from pathlib import Path

from backup_server.database import LogDB
from tests.helpers import make_step, make_task_status
from tests.test_database import _old_schema_db
from web.dashboard_data import get_task_history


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
