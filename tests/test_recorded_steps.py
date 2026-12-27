"""What a run writes down of each step: the record in the status, the events for the progress
view, and when ``on_change`` hears of it, for every way a step can end (#289)."""

import logging
import subprocess

import pytest

from backup_server import backup_task, task_lock
from backup_server.backup_task import BackupTask
from backup_server.stop import StopSignal

START = {"event": "step_start"}
WELL = {"event": "step_end", "success": True}
FAILED = {"event": "step_end", "success": False}
STOPPED = {**FAILED, "stopped": True}
SKIPPED = {"event": "step_skipped"}
NO_SNAPSHOT = "No new snapshot to count"
PREVIOUS = "Previous step failed"


@pytest.fixture
def run(tmp_path, monkeypatch, caplog):
    """Run a task whose scripts answer as given, and return its status, its events, and the
    step the status was on, with how many had ended, each time ``on_change`` was called."""
    source, store = tmp_path / "source", tmp_path / "store"
    (store / "docs").mkdir(parents=True)
    source.mkdir()
    (source / "a").write_text("a")
    caplog.set_level(logging.INFO)

    def start(answers=None, stop_at=None, before=None, count=None):
        stop, changes = StopSignal(), []

        def runner(cmd, **kwargs):
            script = str(cmd[0]).rsplit("/", 1)[-1]
            if script == stop_at:
                stop.stop()
            code, stderr = (answers or {}).get(script, (0, ""))
            return subprocess.CompletedProcess(cmd, code, "", stderr)

        monkeypatch.setattr(StopSignal, "run", lambda self, cmd, **kwargs: runner(cmd))
        if count:
            def fails(*args, **kwargs):
                if isinstance(count, str):
                    stop.stop()
                    stop.check()
                raise count
            monkeypatch.setattr(backup_task, "count_task", fails)
        task = {"name": "docs", "dir_source": str(source), "excludes": []}
        if before:
            task["before_backup"] = before
        status = BackupTask(
            task=task, dir_local=str(store), dir_remote=str(tmp_path / "second"),
            work_dir=tmp_path, runner=runner, stop=stop,
            on_change=lambda s: changes.append(((s["step"] or {}).get("step"), len(s["steps"]))),
        ).start()
        events = [r.progress for r in caplog.records if hasattr(r, "progress")]
        return status, events, changes

    (tmp_path / "second").mkdir()
    return start


def _expected(*steps) -> list[dict]:
    return [{**event, "task": "docs", "step": name} for name, events in steps for event in events]


WHOLE = [(None, 0), ("backup", 0), (None, 1), ("retention", 1), (None, 2), ("sync", 2),
         (None, 3), ("space", 3), (None, 4)]


def _outcome(status) -> list[tuple]:
    return [(s["step"], s["success"], s.get("skipped", False), s.get("skip_reason"))
            for s in status["steps"]]


def test_a_run_that_went_well(run, tmp_path):
    status, events, changes = run()
    assert _outcome(status) == [(step, True, False, None)
                                for step in ("backup", "retention", "sync", "space")]
    assert events == _expected(*((step, (START, WELL))
                                 for step in ("backup", "retention", "sync", "space")))
    assert changes == WHOLE
    assert status["success"] is True and status["step"] is None


def test_what_is_in_the_record_of_a_step(run, tmp_path):
    status, _, _ = run()
    store = tmp_path / "store"
    for step, log, source, to in (
            ("backup", "docs_backup.log", f"{tmp_path}/source/", f"{store}/"),
            ("retention", "docs_remove_old.log", f"{store}/", None),
            ("sync", "docs_sync_remote.log", f"{store}/", f"{tmp_path}/second/"),
            ("space", "docs_space.log", f"{store}/docs", None)):
        record = next(s for s in status["steps"] if s["step"] == step)
        assert list(record) == ["step", "dir_from", "dir_to", "success", "dt_start", "dt_end",
                                "time_elapsed", "file_log"]
        assert (record["dir_from"], record["dir_to"]) == (source, to)
        assert record["file_log"] == tmp_path / log
        assert record["dt_start"] <= record["dt_end"] and record["time_elapsed"] == "00:00:00"


def test_a_step_that_failed(run):
    status, events, changes = run({"delete_old_backups.sh": (1, "error: no room")})
    assert _outcome(status) == [
        ("backup", True, False, None),
        ("retention", False, False, "The step failed: error: no room"),
        ("sync", False, True, PREVIOUS),
        ("space", True, False, None)]
    assert events == _expected(("backup", (START, WELL)), ("retention", (START, FAILED)),
                               ("sync", (SKIPPED,)), ("space", (START, WELL)))
    assert changes == [*WHOLE[:5], ("space", 3), (None, 4)]
    assert status["success"] is False and "stopped" not in status


def test_the_backup_that_failed(run, tmp_path):
    status, events, changes = run({"backup.sh": (1, "error: gone")})
    assert _outcome(status) == [
        ("backup", False, False, "The step failed: error: gone"),
        ("retention", False, True, PREVIOUS), ("sync", False, True, PREVIOUS),
        ("space", False, True, NO_SNAPSHOT)]
    assert events == _expected(("backup", (START, FAILED)), ("retention", (SKIPPED,)),
                               ("sync", (SKIPPED,)), ("space", (SKIPPED,)))
    assert changes == WHOLE[:3]
    skipped = status["steps"][1]
    assert (skipped["dir_from"], skipped["dir_to"], skipped["time_elapsed"]) \
        == (f"{tmp_path}/source", str(tmp_path / "store"), "00:00:00")
    assert skipped["file_log"] == tmp_path / "docs_retention.log"


def test_what_runs_before_the_backup_failed(run, tmp_path):
    status, events, _ = run({"sh": (3, "no"), "bash": (3, "no")}, before="prepare")
    step = status["steps"][0]
    assert step["success"] is False and not step.get("skipped") and step["skip_reason"]
    assert step["file_log"] != tmp_path / "docs_backup.log" and step["file_log"].exists()
    assert events[:2] == _expected(("backup", (START, FAILED)))


def test_a_run_that_was_stopped(run):
    status, events, changes = run({"backup.sh": (143, "")}, stop_at="backup.sh")
    assert _outcome(status) == [
        ("backup", False, False, "Stopped during this step"),
        *((step, False, True, status["steps"][1]["skip_reason"])
          for step in ("retention", "sync", "space"))]
    assert events == _expected(("backup", (START, STOPPED)), ("retention", (SKIPPED,)),
                               ("sync", (SKIPPED,)), ("space", (SKIPPED,)))
    assert changes == WHOLE[:3]
    assert status["stopped"] is True and status["success"] is False


def test_a_run_that_was_stopped_after_its_last_step(run):
    status, events, changes = run(stop_at="sync_backup_to_remote.sh")
    assert _outcome(status)[2:] == [
        ("sync", True, False, None), ("space", False, True, "Not counted: the run was stopped")]
    assert events[-1:] == _expected(("space", (SKIPPED,)))
    assert changes == WHOLE[:7]
    assert status["success"] is True and "stopped" not in status


def test_a_run_that_was_stopped_while_counting(run):
    status, events, changes = run(count="stop")
    assert _outcome(status)[3] == ("space", False, False, "Not counted: the run was stopped")
    assert events[-2:] == _expected(("space", (START, STOPPED)))
    assert changes == WHOLE
    assert status["success"] is True and "stopped" not in status and "space" not in status


def test_the_space_that_cannot_be_counted(run, tmp_path):
    status, events, changes = run(count=OSError("no access"))
    reason = f"Could not count the space of {tmp_path}/store/docs: no access"
    assert _outcome(status)[3] == ("space", False, False, reason)
    assert (tmp_path / "docs_space.log").read_text() == reason + "\n"
    assert events[-2:] == _expected(("space", (START, FAILED)))
    assert changes == WHOLE and status["success"] is True


def test_a_task_that_already_runs(run, tmp_path):
    with task_lock.hold_task_lock(tmp_path) as locked:
        assert locked
        status, events, changes = run()
    reason = "Another run of task 'docs' is in progress"
    assert _outcome(status) == [(step, False, True, reason)
                                for step in ("backup", "retention", "sync", "space")]
    assert events == _expected(*((step, (SKIPPED,))
                                 for step in ("backup", "retention", "sync", "space")))
    assert changes == [] and status["success"] is False
