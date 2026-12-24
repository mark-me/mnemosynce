"""Progress bars on the progress page.

Covers:

- run_state: tasks, steps and the sync progress read from the script's file.
- The backup engine's progress events, and the scheduler applying them.
- The backup step's estimate from earlier runs.
- The sync script's progress file: snapshots to send, files and bytes.
- The progress stream sends a state when progress moves without a log line.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from backup_server.backup_task import BackupTask
from backup_server.database import LogDB
from web import scheduler
from web.dashboard_data import get_step_estimates
from web.run_state import RunState, read_sync_progress, state

SYNC = Path(__file__).parent.parent / "src" / "backup_server" / "sync_backup_to_remote.sh"
needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


def _progress(path: Path, task: str = "T", **values) -> None:
    fields = {"task": task, "snapshots_total": 3, "snapshots_done": 1,
              "snapshot": "2026-02-01", "files": 7, "bytes": 1234, **values}
    path.write_text("".join(f"{k}={v}\n" for k, v in fields.items()))


# --- run_state ---------------------------------------------------------------


def test_read_sync_progress(tmp_path):
    f = tmp_path / "p"
    _progress(f)
    assert read_sync_progress(str(f), "T") == {
        "snapshot": "2026-02-01", "snapshots_total": 3, "snapshots_done": 1,
        "snapshots_failed": 0, "files": 7, "bytes": 1234, "speed": 0, "bwlimit": None,
    }


def test_read_sync_progress_of_another_task_or_missing_file(tmp_path):
    f = tmp_path / "p"
    _progress(f, task="Other")
    assert read_sync_progress(str(f), "T") is None
    assert read_sync_progress(str(tmp_path / "missing"), "T") is None


def test_read_sync_progress_tolerates_bad_numbers(tmp_path):
    f = tmp_path / "p"
    _progress(f, bytes="lots", snapshot="")
    result = read_sync_progress(str(f), "T")
    assert result["bytes"] == 0
    assert result["snapshot"] is None


def test_a_run_and_its_steps_show_the_time_of_day():
    run = RunState()
    run.start("home")
    run.step_running("backup")
    run.finish(success=True)
    snap = run.snapshot()
    for shown in (snap["started"], snap["steps"][0]["started"], snap["ended"]):
        assert re.fullmatch(r"\d\d:\d\d:\d\d \S+", shown)


def test_task_started_resets_steps_and_reports_position():
    rs = RunState()
    rs.start("a, b", estimates={"b": {"backup": 60}})
    rs.task_started("a", 1, 2)
    rs.step_running("backup")
    rs.step_done("backup", success=True)
    rs.task_started("b", 2, 2)
    snap = rs.snapshot()
    assert snap["task"] == {"name": "b", "index": 2, "total": 2}
    assert snap["estimate"] == {"backup": 60}
    assert [s["state"] for s in snap["steps"]] == ["pending"] * 4


def test_step_times_and_skipped():
    rs = RunState()
    rs.start("a")
    rs.task_started("a", 1, 1)
    rs.step_running("backup")
    rs.step_done("backup", success=False)
    rs.step_skipped("retention")
    steps = {s["name"]: s for s in rs.snapshot()["steps"]}
    assert steps["backup"]["ended_at"] >= steps["backup"]["started_at"] > 0
    assert steps["retention"]["state"] == "skipped"


def test_sync_progress_only_once_the_sync_step_started(tmp_path):
    f = tmp_path / "p"
    _progress(f, task="a")
    rs = RunState()
    rs.start("a", progress_file=str(f))
    rs.task_started("a", 1, 1)
    assert rs.snapshot()["sync"] is None
    rs.step_running("sync")
    assert rs.snapshot()["sync"]["files"] == 7


def test_sync_progress_is_kept_after_the_file_is_gone(tmp_path):
    """The scheduler removes the file after the run; the page still shows how
    far the sync got."""
    f = tmp_path / "p"
    _progress(f, task="a", snapshots_done=3, snapshot="")
    rs = RunState()
    rs.start("a", progress_file=str(f))
    rs.task_started("a", 1, 1)
    rs.step_running("sync")
    rs.step_done("sync", success=True)
    rs.finish(success=True)
    f.unlink()
    assert rs.snapshot()["sync"]["snapshots_done"] == 3


# --- engine events -----------------------------------------------------------


def _task(work_dir, src_dir, dst_dir, runner, **kwargs) -> BackupTask:
    return BackupTask(
        task={"name": "test-task", "dir_source": str(src_dir), "excludes": []},
        dir_local=str(dst_dir),
        dir_remote="user@host:/remote",
        work_dir=work_dir,
        runner=runner,
        **kwargs,
    )


def _events(caplog) -> list[tuple]:
    return [
        (r.progress["event"], r.progress.get("step"), r.progress.get("success"))
        for r in caplog.records if hasattr(r, "progress")
    ]


def test_engine_reports_each_step(work_dir, src_dir, dst_dir, fake_runner, caplog):
    caplog.set_level(logging.INFO, logger="backup_server")
    (dst_dir / "test-task").mkdir()
    _task(work_dir, src_dir, dst_dir, fake_runner(returncode=0)).start()
    assert _events(caplog) == [
        ("step_start", "backup", None), ("step_end", "backup", True),
        ("step_start", "retention", None), ("step_end", "retention", True),
        ("step_start", "sync", None), ("step_end", "sync", True),
        ("step_start", "space", None), ("step_end", "space", True),
    ]


def test_engine_reports_skipped_steps(work_dir, src_dir, dst_dir, fake_runner_sequence, caplog):
    caplog.set_level(logging.INFO, logger="backup_server")
    task = _task(work_dir, src_dir, dst_dir, fake_runner_sequence([(1, "fatal error")]))
    task._test_locations_local = lambda: True
    task.start()
    assert _events(caplog) == [
        ("step_start", "backup", None), ("step_end", "backup", False),
        ("step_skipped", "retention", None), ("step_skipped", "sync", None),
        ("step_skipped", "space", None),
    ]


def test_scripts_get_the_progress_file(work_dir, src_dir, dst_dir, tmp_path):
    envs = []

    def runner(cmd, **kwargs):
        envs.append(kwargs.get("env"))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    progress_file = tmp_path / "progress"
    task = _task(work_dir, src_dir, dst_dir, runner, progress_file=progress_file)
    task._sync_remote()
    assert envs[0]["MNEMOSYNCE_PROGRESS_FILE"] == str(progress_file)
    assert envs[0]["MNEMOSYNCE_TASK"] == "test-task"


def test_step_whose_script_cannot_start_fails(work_dir, src_dir, dst_dir, caplog):
    """A runner that raises OSError (bash missing, say) fails the step and
    reports its end, instead of leaving it running in the progress view."""
    caplog.set_level(logging.INFO, logger="backup_server")

    def runner(cmd, **kwargs):
        raise FileNotFoundError("bash")

    task = _task(work_dir, src_dir, dst_dir, runner)
    assert task._backup() is False
    assert _events(caplog) == [("step_start", "backup", None), ("step_end", "backup", False)]
    assert task._status["steps"][0]["success"] is False


def test_scheduler_applies_progress_events():
    handler = scheduler._create_state_handler()
    log = logging.getLogger("backup_server.test_progress")

    def emit(msg, **progress):
        handler.handle(log.makeRecord(log.name, logging.INFO, __file__, 0, msg, (), None,
                                      extra={"progress": progress}))

    state.start("a, b")
    try:
        emit("Task 'b' starting", event="task_start", task="b", index=2, total=2)
        emit("backup started", event="step_start", task="b", step="backup")
        emit("backup failed", event="step_end", task="b", step="backup", success=False)
        emit("retention skipped", event="step_skipped", task="b", step="retention")
        emit("an ordinary line")
        snap = state.snapshot()
    finally:
        state.finish(success=True)
    assert snap["task"] == {"name": "b", "index": 2, "total": 2}
    assert [s["state"] for s in snap["steps"]] == ["failed", "skipped", "pending", "pending"]
    assert snap["seq"] == 5


def test_run_hands_the_engine_a_progress_file_and_removes_it(app, monkeypatch):
    seen = {}

    def fake(app, config_path, gmail_password, task_name=None, progress_file=None,
             stop=None):
        Path(progress_file).write_text("task=t0\n")
        seen["file"] = Path(progress_file)

    monkeypatch.setattr(scheduler, "_run_with_live_output", fake)
    scheduler._run_backup(app, "t0")
    assert seen["file"].name == "sync"
    assert not seen["file"].parent.exists()


def test_run_goes_on_without_a_progress_folder(app, monkeypatch):
    """Temporary storage full or read-only: the backup still runs."""
    seen = {}

    def no_folder(*a, **k):
        raise OSError("No space left on device")

    def fake(app, config_path, gmail_password, task_name=None, progress_file=None,
             stop=None):
        seen["progress_file"] = progress_file

    monkeypatch.setattr(scheduler.tempfile, "mkdtemp", no_folder)
    monkeypatch.setattr(scheduler, "_run_with_live_output", fake)
    scheduler._run_backup(app, "t0")
    assert seen == {"progress_file": None}
    assert state.snapshot()["success"] is True


# --- estimates ---------------------------------------------------------------


def _store_steps(db_path: Path, rows: list[tuple]) -> None:
    """rows: (task, step, start, seconds, success)"""
    LogDB(str(db_path)).close()  # creates the table
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            "INSERT INTO task_run (id_task, dt_task_start, id_step, dt_step_start,"
            " dt_step_end, success_step) VALUES (?, ?, ?, ?, ?, ?)",
            [(t, start, step, start, start + secs, ok) for t, step, start, secs, ok in rows],
        )


def test_estimate_is_median_of_recent_successful_runs(tmp_path):
    db = tmp_path / "log.db"
    _store_steps(db, [
        ("a", "backup", 100, 9999, 1),  # older than the last five
        ("a", "backup", 200, 10, 1),
        ("a", "backup", 300, 20, 1),
        ("a", "backup", 400, 30, 1),
        ("a", "backup", 500, 500, 0),   # failed: left out
        ("a", "backup", 600, 40, 1),
        ("a", "backup", 700, 1000, 1),  # one slow run barely moves a median
        ("a", "sync", 800, 5, 1),
        ("b", "sync", 800, 5, 1),
        ("c", "backup", 100, 8, 1),
    ])
    assert get_step_estimates(db, "backup") == {"a": 30, "c": 8}


def test_estimate_without_history(tmp_path):
    assert get_step_estimates(tmp_path / "missing.db") == {}


# --- sync script -------------------------------------------------------------


@pytest.fixture
def sync_dirs(tmp_path):
    task = tmp_path / "local" / "T"
    for day, size in (("2026-01-01", 1000), ("2026-02-01", 2000)):
        (task / day).mkdir(parents=True)
        (task / day / "f").write_bytes(b"x" * size)
    (tmp_path / "remote").mkdir()
    return tmp_path


def _spy_mv(tmp_path: Path) -> tuple[Path, Path]:
    """An mv on PATH that records every progress file it moves into place."""
    bin_dir, writes = tmp_path / "bin", tmp_path / "writes"
    bin_dir.mkdir(exist_ok=True)
    real = shutil.which("mv")
    (bin_dir / "mv").write_text(
        f'#!/bin/sh\ncat "$2" >> "{writes}"\necho "--" >> "{writes}"\nexec "{real}" "$@"\n'
    )
    (bin_dir / "mv").chmod(0o755)
    return bin_dir, writes


def _run_sync(
    tmp_path: Path, bin_dir: Path | None = None, progress: Path | None = None, rc: int = 0
) -> Path:
    progress = progress or tmp_path / "progress"
    env = {
        **os.environ,
        "MNEMOSYNCE_SSH_CONFIG": str(tmp_path / "no-ssh-config"),
        "MNEMOSYNCE_PROGRESS_FILE": str(progress),
        "MNEMOSYNCE_TASK": "Task T",
    }
    if bin_dir:
        env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    result = subprocess.run(
        ["bash", str(SYNC), "T", str(tmp_path / "local"), str(tmp_path / "remote")],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode == rc, result.stderr
    return progress


def _writes(writes: Path) -> list[dict]:
    blocks = writes.read_text().split("--\n")
    return [dict(line.split("=", 1) for line in b.splitlines()) for b in blocks if b.strip()]


@needs_rsync
def test_sync_writes_progress(sync_dirs):
    bin_dir, writes = _spy_mv(sync_dirs)
    progress = _run_sync(sync_dirs, bin_dir)

    final = read_sync_progress(str(progress), "Task T")
    assert final == {"snapshot": None, "snapshots_total": 2, "snapshots_done": 2,
                     "snapshots_failed": 0, "files": 0, "bytes": 0,
                     "speed": 0, "bwlimit": None}
    seen = _writes(writes)
    assert seen[0]["snapshots_total"] == "2" and seen[0]["snapshot"] == ""
    second = [w for w in seen if w["snapshot"] == "2026-02-01"]
    assert second and second[0]["snapshots_done"] == "1"
    # rsync's own counts for a snapshot: one file of 1000 bytes in the first
    first = [w for w in seen if w["snapshot"] == "2026-01-01"]
    assert max(int(w["bytes"]) for w in first) == 1000
    assert max(int(w["files"]) for w in first) == 1


@needs_rsync
def test_sync_counts_only_snapshots_it_sends(sync_dirs):
    _run_sync(sync_dirs)
    progress = _run_sync(sync_dirs)
    # The older snapshot is complete on the remote; the newest is always sent
    assert read_sync_progress(str(progress), "Task T")["snapshots_total"] == 1


@needs_rsync
def test_sync_without_progress_file_writes_none(sync_dirs):
    env = {**os.environ, "MNEMOSYNCE_SSH_CONFIG": str(sync_dirs / "no-ssh-config")}
    env.pop("MNEMOSYNCE_PROGRESS_FILE", None)
    subprocess.run(
        ["bash", str(SYNC), "T", str(sync_dirs / "local"), str(sync_dirs / "remote")],
        env=env, check=True, capture_output=True,
    )
    assert (sync_dirs / "remote" / "T" / "2026-02-01" / "f").exists()
    assert not list(sync_dirs.rglob("progress*"))


def _failing_rsync(tmp_path: Path, snapshot: str) -> Path:
    """An rsync on PATH that fails sending *snapshot* and runs the real one otherwise."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    real = shutil.which("rsync")
    (bin_dir / "rsync").write_text(
        f'#!/bin/sh\ncase "$*" in */{snapshot}/*) exit 23 ;; esac\nexec "{real}" "$@"\n'
    )
    (bin_dir / "rsync").chmod(0o755)
    return bin_dir


@needs_rsync
def test_sync_counts_failed_snapshots_apart(sync_dirs):
    progress = _run_sync(sync_dirs, _failing_rsync(sync_dirs, "2026-01-01"), rc=23)
    final = read_sync_progress(str(progress), "Task T")
    assert (final["snapshots_done"], final["snapshots_failed"]) == (1, 1)


@needs_rsync
def test_sync_notes_a_progress_file_it_cannot_write(sync_dirs):
    _run_sync(sync_dirs, progress=sync_dirs / "missing" / "progress")
    log = (sync_dirs / "local" / "T" / "T_sync_remote.log").read_text()
    assert log.count("Cannot write the progress file") == 1
    assert (sync_dirs / "remote" / "T" / "2026-02-01" / "f").exists()


# --- progress stream ---------------------------------------------------------


def _next_state(chunks) -> dict:
    for chunk in chunks:
        text = chunk.decode() if isinstance(chunk, bytes) else chunk
        if text.startswith("event: state"):
            return json.loads(text.split("data: ", 1)[1])
    raise AssertionError("stream ended without a state event")


def test_stream_sends_state_when_progress_moves(client):
    state.start("a")
    state.task_started("a", 1, 1)
    try:
        resp = client.get("/progress/stream", buffered=False)
        chunks = iter(resp.response)
        assert _next_state(chunks)["steps"][0]["state"] == "pending"
        state.step_running("backup")  # no log line
        assert _next_state(chunks)["steps"][0]["state"] == "running"
    finally:
        state.finish(success=True)
    resp.close()


def test_progress_file_is_read_without_the_lock(tmp_path, monkeypatch):
    """The backup thread needs the lock for every log line, so the file is
    read while the lock is free."""
    rs = RunState()
    rs.start("a", progress_file=str(tmp_path / "p"))
    rs.task_started("a", 1, 1)
    rs.step_running("sync")
    held = []

    def read(path, task):
        held.append(rs._lock.locked())
        return {"snapshots_total": 1}

    monkeypatch.setattr("web.run_state.read_sync_progress", read)
    assert rs.snapshot()["sync"] == {"snapshots_total": 1}
    assert held == [False]
