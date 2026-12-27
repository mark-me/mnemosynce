"""A running backup on the dashboard and in the navbar.

Covers:

- run_state: the tasks of a run and the result of each task.
- The dashboard: the running card, hidden while idle, with the run state for
  the script; the task rows and start buttons the script updates.
- The navbar's dot, on every page in operations mode.
- The progress view counts a failed task as a failed run.
- run_status.js, the display logic, run in Node.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from web import runs
from web.run_state import RunState, state

_SCRIPT = Path(__file__).parent.parent / "src" / "web" / "static" / "js" / "run_status.js"
_ENGLISH = Path(__file__).parent / "js" / "english.js"


def _status(complete: bool) -> dict:
    return {"config": complete, "stores": complete, "tasks": complete,
            "ssh_key": True, "connection": True, "schedule": complete, "complete": complete,
            "has_remote_sources": False, "untested_hosts": []}


@pytest.fixture()
def operations(monkeypatch):
    """The navbar of a finished setup, with Progress and its dot."""
    monkeypatch.setattr("web.setup_state.get_setup_status", lambda app: _status(True))


@pytest.fixture()
def running():
    """A run of two tasks in progress: t0 is busy with its backup."""
    assert runs.try_reserve_run()
    state.start("t0, t1", tasks=["t0", "t1"], estimates={"t0": {"backup": 600}})
    state.task_started("t0", 1, 2)
    state.step_running("backup")
    yield state
    state.finish(success=True)
    runs.release_run()


# --- run_state ---------------------------------------------------------------

def test_run_state_keeps_the_tasks_and_their_results():
    rs = RunState()
    rs.start("a, b, c", tasks=["a", "b", "c"])
    rs.task_started("a", 1, 3)
    rs.task_ended("a", success=False)
    snap = rs.snapshot()
    assert snap["tasks"] == ["a", "b", "c"]
    assert snap["results"] == {"a": False}
    rs.start("d")
    assert rs.snapshot()["tasks"] == [] and rs.snapshot()["results"] == {}


def test_scheduler_records_the_end_of_a_task():
    handler = runs._create_state_handler()
    log = logging.getLogger("backup_server.test_running")
    state.start("a", tasks=["a"])
    try:
        handler.handle(log.makeRecord(
            log.name, logging.INFO, __file__, 0, "Task 'a' failed", (), None,
            extra={"progress": {"event": "task_end", "task": "a", "success": False}},
        ))
        assert state.snapshot()["results"] == {"a": False}
    finally:
        state.finish(success=True)


# --- dashboard and navbar ----------------------------------------------------

def _dot(html: str) -> str:
    """The navbar's dot; fails when the page has none."""
    return re.search(r'<span class="run-dot[^>]*>', html).group(0)


def _initial_state(html: str) -> dict:
    m = re.search(r'<script type="application/json" id="run-state-initial">(.*?)</script>',
                  html, re.S)
    return json.loads(m.group(1))


def test_idle_dashboard_hides_the_card_and_the_dot(app, client, operations):
    html = client.get("/dashboard/").get_data(as_text=True)
    assert re.search(r'id="run-card"[^>]*\shidden', html)
    assert " hidden" in _dot(html)
    assert _initial_state(html)["active"] is False
    assert "js/run_status.js" in html


def test_dashboard_shows_a_running_backup(app, client, operations, running):
    html = client.get("/dashboard/").get_data(as_text=True)
    assert not re.search(r'id="run-card"[^>]*\shidden', html)
    assert " hidden" not in _dot(html)
    snap = _initial_state(html)
    assert snap["active"] is True
    assert snap["task"] == {"name": "t0", "index": 1, "total": 2}
    assert snap["tasks"] == ["t0", "t1"]
    assert snap["estimate"] == {"backup": 600}
    # The rows and start buttons the script marks
    assert '<tr data-task="t0">' in html and '<tr data-task="t1">' in html
    assert html.count("data-start-button") >= 2


def test_navbar_dot_on_other_pages(app, client, operations, running):
    html = client.get("/schedule/").get_data(as_text=True)
    assert " hidden" not in _dot(html)
    assert "js/run_status.js" in html


def test_no_run_status_in_the_wizard(app, client, monkeypatch):
    """The wizard has no Progress item and no progress state to poll."""
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda *a, **k: False)
    monkeypatch.setattr("web.setup_state.get_setup_status", lambda app: _status(False))
    html = client.get("/setup/config").get_data(as_text=True)
    assert "nav-run-dot" not in html
    assert "js/run_status.js" not in html


def test_progress_view_counts_a_failed_task(app, client):
    state.start("a, b", tasks=["a", "b"])
    state.task_ended("a", success=True)
    state.task_ended("b", success=False)
    state.finish(success=True)
    html = client.get("/activity/").get_data(as_text=True)
    badge = re.search(r'<span id="status-badge".*?</span>', html, re.S).group(0)
    assert "Failed" in badge and "Completed" not in badge


# --- run_status.js -----------------------------------------------------------

_JS_CHECKS = r"""
const assert = require("assert");
const RS = require(process.argv[1]);
const steps = (b, r, s) => [{name: "backup", state: b, started_at: 1000},
                            {name: "retention", state: r}, {name: "sync", state: s}];
const run = {active: true, task: {name: "home", index: 2, total: 3},
             tasks: ["docs", "home", "photos"], results: {docs: true},
             estimate: {backup: 600}, steps: steps("running", "pending", "pending")};

// The backup step against its usual duration
let p = RS.stepProgress(run, 1300);
assert.strictEqual(p.pct, 50);
assert.strictEqual(p.text, "about 5 min left");
p = RS.stepProgress(run, 1700);
assert.strictEqual(p.tone, "warning");
p = RS.stepProgress({...run, estimate: {}}, 1030);
assert.strictEqual(p.pct, null);
assert.strictEqual(p.text, "30 s · no estimate yet");

// Retention and sync
p = RS.stepProgress({...run, steps: steps("success", "running", "pending")}, 0);
assert.strictEqual(p.pct, null);
const syncing = {...run, steps: steps("success", "success", "running"),
                 sync: {snapshots_total: 5, snapshots_done: 2, snapshots_failed: 0}};
p = RS.stepProgress(syncing, 0);
assert.strictEqual(p.pct, 40);
assert.strictEqual(p.text, "snapshot 3 of 5");
assert.strictEqual(RS.stepProgress({...syncing, sync: null}, 0).text, "Checking the remote store");
assert.strictEqual(RS.stepProgress({...run, steps: steps("success", "pending", "pending")}, 0).text,
                   "Starting");

// The task and the rows
assert.strictEqual(RS.taskLabel(run), "home · task 2 of 3");
assert.strictEqual(RS.taskLabel({...run, task: {name: "home", index: 1, total: 1}}), "home");
assert.deepStrictEqual(RS.taskStates(run), {home: "running", photos: "waiting"});
assert.deepStrictEqual(RS.taskStates({...run, active: false}), {});

// How it ended: a failed task makes a failed run
assert.deepStrictEqual(RS.outcome({success: true, results: {a: true, b: false, c: true}}),
                       {ok: false, text: "1 of 3 tasks failed: b"});
assert.deepStrictEqual(RS.outcome({success: true, results: {a: true, b: true}}),
                       {ok: true, text: "All 2 tasks succeeded"});
assert.strictEqual(RS.outcome({success: false, results: {}}).ok, false);

// A restore: its one step, in files and bytes
const restoring = {kind: "restore", steps: [{name: "restore", state: "running"}],
                   restore: {files: 3, bytes: 250, files_total: 10, bytes_total: 1000}};
assert.deepStrictEqual(RS.stepProgress(restoring, 0),
  {step: restoring.steps[0], pct: 25, tone: "", text: "3 of 10 files"});
assert.strictEqual(RS.stepProgress({...restoring, restore: null}, 0).text, "Checking the source");
assert.deepStrictEqual(RS.outcome({kind: "restore", success: true}), {ok: true, text: "Restored"});
assert.strictEqual(RS.outcome({kind: "restore", success: false}).ok, false);

// A check of a snapshot: the same, until the snapshot is counted
const checking = {kind: "check", steps: [{name: "check", state: "running"}],
                  check: {files: 5, bytes: 250, files_total: 10, bytes_total: 1000}};
assert.strictEqual(RS.stepProgress(checking, 0).text, "5 of 10 files");
assert.strictEqual(RS.stepProgress({...checking, check: null}, 0).text, "Counting the snapshot");
assert.deepStrictEqual(RS.outcome({kind: "check", success: true}),
                       {ok: true, text: "No faults found"});
assert.strictEqual(RS.outcome({kind: "check", success: false}).ok, false);

// A trial of a restore, which does not count
const trying = {kind: "trial", steps: [{name: "trial", state: "running"}]};
assert.deepStrictEqual(RS.stepProgress(trying, 0),
  {step: trying.steps[0], pct: null, tone: "", text: "Fetching and comparing"});
assert.strictEqual(RS.title(trying, "running"), "Trial running");
assert.strictEqual(RS.busyText(trying), "A trial is running");
assert.ok(RS.stopQuestion(trying).startsWith("Stop the trial?"));
assert.deepStrictEqual(RS.outcome({kind: "trial", success: true}),
                       {ok: true, text: "The restore works"});
assert.strictEqual(RS.outcome({kind: "trial", success: false}).ok, false);
assert.deepStrictEqual(RS.outcome({kind: "trial", success: true, stopped: true}),
                       {ok: false, stopped: true, text: "Stopped: nothing was changed"});

assert.strictEqual(RS.fmtDuration(3600 + 120), "1 h 2 min");
console.log("ok");
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_run_status_display_logic():
    result = subprocess.run(
        ["node", "-r", str(_ENGLISH), "-e", _JS_CHECKS, str(_SCRIPT)],
        capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
