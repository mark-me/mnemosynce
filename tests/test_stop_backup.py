"""Stopping a running backup (#190).

Covers:

- StopSignal: a command and all it started end, by force only when asked to.
- Whole runs with the real scripts and rsync, stopped in each step: every
  snapshot in both stores is whole, and the next run succeeds.
- What a stopped run is called: not a success, not a failure, no report.
- The run state, the Stop button of both pages, the history and the figures.
- run_status.js: the question before stopping, and how a stopped run ended.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

import backup_server.backup_task as task_module
import backup_server.main as main_module
from backup_server.database import LogDB
from backup_server.stop import NOT_RUN_STEP, STOPPED_SPACE, STOPPED_STEP, Stopped, StopSignal
from backup_server.weekly_summary import compose, subject, summarise
from tests.helpers import make_step, make_task_status
from web import runs
from web.dashboard_data import get_summary, get_task_history
from web.run_state import RunState, state

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")
TODAY = YESTERDAY = ""


@pytest.fixture(autouse=True)
def _the_day(monkeypatch):
    """The day as each test starts: the suite may have started before midnight."""
    today = date.today()
    monkeypatch.setitem(globals(), "TODAY", today.isoformat())
    monkeypatch.setitem(globals(), "YESTERDAY", (today - timedelta(days=1)).isoformat())


def _wait_for(condition, seconds: float = 10) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.02)


# --- StopSignal --------------------------------------------------------------

def test_a_command_runs_as_subprocess_run_does():
    stop = StopSignal()
    done = stop.run(["sh", "-c", "cat; echo err >&2; exit 3"], input="in", text=True)
    assert (done.returncode, done.stdout, done.stderr) == (3, "in", "err\n")
    with pytest.raises(subprocess.TimeoutExpired):
        stop.run(["sleep", "30"], timeout=0.1)
    with pytest.raises(OSError):
        stop.run(["/no/such/command"])


@pytest.mark.parametrize("size", [2, 3_000_000])
def test_a_command_that_takes_a_while_gets_its_input_once_and_whole(size):
    """Longer than the half second after which it is looked at again (#265)."""
    done = StopSignal().run(["sh", "-c", "sleep 0.7; cat; sleep 0.7"], input="x" * size, text=True)
    assert (done.returncode, done.stdout) == (0, "x" * size)


def test_a_command_with_input_is_stopped_and_timed_out_as_any_other():
    stop = StopSignal()
    threading.Timer(0.7, stop.stop).start()
    started = time.monotonic()
    assert stop.run(["sleep", "30"], input="in", text=True).returncode != 0
    with pytest.raises(subprocess.TimeoutExpired):
        StopSignal().run(["sleep", "30"], input="in", text=True, timeout=0.7)
    assert time.monotonic() - started < 10


def test_a_stop_ends_the_command_and_what_it_started(tmp_path):
    stop = StopSignal()
    pid = tmp_path / "pid"
    threading.Thread(target=lambda: (_wait_for(pid.exists), stop.stop())).start()
    started = time.monotonic()
    done = stop.run(["sh", "-c", f"sleep 30 & echo $! > {pid}.n; mv {pid}.n {pid}; wait"])
    assert done.returncode != 0 and time.monotonic() - started < 5
    child = Path(f"/proc/{pid.read_text().strip()}/stat")

    def ended() -> bool:
        try:
            return child.read_text().split()[2] == "Z"
        except (FileNotFoundError, ProcessLookupError):  # gone, also while it is read
            return True

    _wait_for(ended)


def test_a_command_that_ignores_the_stop_is_ended_by_force_only_when_told_to(tmp_path):
    ready = tmp_path / "ready"
    script = f"trap '' TERM; touch {ready}; sleep 1.5; echo done"
    for kill_after, output in ((None, "done\n"), (0.2, "")):
        ready.unlink(missing_ok=True)
        stop = StopSignal()
        threading.Thread(target=lambda s=stop: (_wait_for(ready.exists), s.stop())).start()
        assert stop.run(["sh", "-c", script], text=True, kill_after=kill_after).stdout == output


def test_nothing_starts_after_a_stop(tmp_path):
    stop = StopSignal()
    stop.stop()
    assert stop.run(["touch", str(tmp_path / "x")]).returncode != 0
    assert not (tmp_path / "x").exists()
    with pytest.raises(Stopped):
        stop.check()


# --- Whole runs, with the real scripts ---------------------------------------

class Server:
    """Two tasks with a local and a remote store in *root*, and an rsync that
    waits, once it copied everything, on the call whose arguments match."""

    def __init__(self, root: Path, monkeypatch) -> None:
        self.root, self.monkeypatch = root, monkeypatch
        self.names = [f"docs-{root.name}", f"photos-{root.name}"]
        self.config = root / "config.yml"
        self.waiting = root / "waiting"
        self.reports: list = []
        tasks = []
        for name in self.names:
            source = root / "source" / name
            (source / "sub").mkdir(parents=True)
            (source / "a").write_text("one")
            (source / "sub" / "b").write_text("same")
            tasks.append({"name": name, "dir_source": str(source)})
        self.tasks = tasks
        self.write_config()
        monkeypatch.setattr(main_module, "get_config", lambda: type("C", (), {
            "DB_PATH": str(root / "log.db"), "SSH_CONFIG_PATH": root / "none"})())
        monkeypatch.setattr(main_module, "_report", lambda *a: self.reports.append(
            [s["name"] for s in a[3]]))
        monkeypatch.chdir(root)
        self.bin = root / "bin"
        self.bin.mkdir()
        monkeypatch.setenv("PATH", f"{self.bin}{os.pathsep}{os.environ['PATH']}")

    def write_config(self) -> None:
        self.config.write_text(yaml.dump({
            "dir_backup_local": str(self.root / "local"),
            "dir_backup_remote": str(self.root / "remote"),
            "email_sender": "", "email_report": "", "email_admin": "", "tasks": self.tasks}))
        (self.root / "remote").mkdir(exist_ok=True)

    def rsync_waits_on(self, pattern: str) -> None:
        real = shutil.which("rsync", path=os.environ["PATH"].split(os.pathsep, 1)[1])
        fake = self.bin / "rsync"
        fake.write_text(f'#!/bin/bash\ncase "$*" in {pattern})\n  "{real}" "$@" || exit\n'
                        f'  touch "{self.waiting}"; exec sleep 30 ;;\nesac\nexec "{real}" "$@"\n')
        fake.chmod(0o755)

    def run(self, stop: StopSignal | None = None) -> None:
        main_module.main(str(self.config), mail_settings={}, stop=stop)

    def run_and_stop(self, when=None) -> None:
        """A run that is stopped as soon as *when*, or rsync waiting, is so."""
        stop = StopSignal()
        when = when or self.waiting.exists
        thread = threading.Thread(target=lambda: (_wait_for(when), stop.stop()))
        thread.start()
        started = time.monotonic()
        self.run(stop)
        thread.join()
        assert time.monotonic() - started < 15
        (self.bin / "rsync").unlink(missing_ok=True)
        self.waiting.unlink(missing_ok=True)

    def yesterday(self) -> None:
        """A run of yesterday: its snapshots in both stores get that date."""
        self.run()
        for name in self.names:
            for store in ("local", "remote"):
                folder = self.root / store / name
                (folder / TODAY).rename(folder / YESTERDAY)
            synced = self.root / "local" / name / "synced_remote.lst"
            synced.write_text(synced.read_text().replace(TODAY, YESTERDAY))
        self.reports.clear()

    def change(self) -> None:
        for task in self.tasks:
            (Path(task["dir_source"]) / "a").write_text("two!")

    def snapshots(self, store: str, name: str) -> dict[str, str]:
        """Per dated snapshot what is in file a; each must be whole."""
        found = {}
        for folder in sorted((self.root / store / name).glob("[0-9]*-*-*")):
            assert (folder / "sub" / "b").read_text() == "same"
            found[folder.name] = (folder / "a").read_text()
        return found

    def leftovers(self, store: str, name: str) -> list[str]:
        return [p.name for p in (self.root / store / name).glob(".*-????-??-??")]

    def last_run(self, name: str) -> dict:
        return get_task_history(self.root / "log.db", name)[0]

    def steps(self, name: str) -> dict:
        return {s["step"]: s["skip_reason"] or s["success"] for s in self.last_run(name)["steps"]}

    def assert_next_run_is_whole(self) -> None:
        self.run()
        for name in self.names:
            assert self.last_run(name)["success"]
            for store in ("local", "remote"):
                assert self.snapshots(store, name) == {YESTERDAY: "one", TODAY: "two!"}
                assert self.leftovers(store, name) == []


@pytest.fixture()
def server(tmp_path, monkeypatch):
    server = Server(tmp_path, monkeypatch)
    server.yesterday()
    server.change()
    return server


@needs_rsync
def test_a_remote_store_that_answers_slowly_gets_its_copy(server):
    """The look at the store before the sync takes longer than half a second (#265)."""
    slow = server.bin / "sh"
    slow.write_text('#!/bin/bash\n[ "$1" = -s ] && sleep 0.7\nexec /bin/sh "$@"\n')
    slow.chmod(0o755)
    server.run(StopSignal())
    for name in server.names:
        assert server.last_run(name)["success"], server.steps(name)
        assert server.snapshots("remote", name) == {YESTERDAY: "one", TODAY: "two!"}


def test_a_stop_during_the_backup_removes_the_unfinished_snapshot(server):
    first, second = server.names
    server.rsync_waits_on(f"*/source/{first}*")
    server.run_and_stop()

    assert server.last_run(first)["stopped"] and not server.last_run(first)["success"]
    assert server.steps(first) == {"backup": STOPPED_STEP, "retention": NOT_RUN_STEP,
                                   "sync": NOT_RUN_STEP, "space": NOT_RUN_STEP}
    assert server.last_run(second)["success"]  # yesterday's: it did not start
    assert len(get_task_history(server.root / "log.db", second)) == 1
    assert server.snapshots("local", first) == {YESTERDAY: "one"}
    assert server.leftovers("local", first) == []
    folder = (server.root / "local" / first).resolve()
    key = hashlib.sha256(f"{folder}\n".encode()).hexdigest()[:16]
    assert not Path(f"/tmp/mnemosynce-backup-{key}.lock").exists()
    assert server.reports == []
    server.assert_next_run_is_whole()


@needs_rsync
def test_a_stop_during_the_second_backup_of_a_day_keeps_the_first(server):
    server.run()
    for task in server.tasks:
        (Path(task["dir_source"]) / "a").write_text("three")
    server.rsync_waits_on(f"*/source/{server.names[0]}*")
    server.run_and_stop()
    for store in ("local", "remote"):
        assert server.snapshots(store, server.names[0]) == {YESTERDAY: "one", TODAY: "two!"}


@needs_rsync
def test_a_second_backup_of_a_day_that_was_not_sent_is_sent_the_next_day(server):
    """The remote has the first of that day, under the same date."""
    first, _ = server.names
    server.run()
    (Path(server.tasks[0]["dir_source"]) / "a").write_text("three")
    server.rsync_waits_on(f"*/local/{first}\\ */remote/")
    server.run_and_stop()
    assert server.steps(first)["sync"] == STOPPED_STEP
    assert server.snapshots("local", first)[TODAY] == "three"
    assert server.snapshots("remote", first)[TODAY] == "two!"

    for store in ("local", "remote"):  # a day goes by
        folder = server.root / store / first
        shutil.rmtree(folder / YESTERDAY)
        (folder / TODAY).rename(folder / YESTERDAY)
    synced = server.root / "local" / first / "synced_remote.lst"
    synced.write_text(synced.read_text().replace(YESTERDAY, "").replace(TODAY, YESTERDAY))
    server.run()
    assert server.snapshots("remote", first) == {YESTERDAY: "three", TODAY: "three"}


@needs_rsync
def test_the_retention_finishes_before_a_stop(server):
    first, _ = server.names
    scripts = server.root / "scripts"
    shutil.copytree(task_module._SCRIPTS_DIR, scripts,
                    ignore=shutil.ignore_patterns("__pycache__"))
    script = scripts / "delete_old_backups.sh"
    script.rename(scripts / "real.sh")
    finished = server.root / "finished"
    script.write_text(f'#!/bin/bash\ntouch "{server.waiting}"\nsleep 1.5\n'
                      f'"{scripts}/real.sh" "$@" && touch "{finished}"\n')
    script.chmod(0o755)
    server.monkeypatch.setattr(task_module, "_SCRIPTS_DIR", scripts)
    server.run_and_stop()

    assert finished.exists()
    assert server.steps(first) == {"backup": True, "retention": True, "sync": NOT_RUN_STEP,
                                   "space": NOT_RUN_STEP}
    assert server.last_run(first)["stopped"]
    assert server.snapshots("local", first) == {YESTERDAY: "one", TODAY: "two!"}
    assert server.snapshots("remote", first) == {YESTERDAY: "one"}
    server.monkeypatch.setattr(task_module, "_SCRIPTS_DIR", Path(task_module.__file__).parent)
    server.assert_next_run_is_whole()


@needs_rsync
def test_a_stop_during_the_sync_never_leaves_a_snapshot_that_looks_whole(server):
    first, _ = server.names
    server.rsync_waits_on(f"*/remote/{first}/.in-progress-*")
    server.run_and_stop()

    assert server.steps(first) == {"backup": True, "retention": True, "sync": STOPPED_STEP,
                                   "space": NOT_RUN_STEP}
    assert server.snapshots("local", first) == {YESTERDAY: "one", TODAY: "two!"}
    assert server.snapshots("remote", first) == {YESTERDAY: "one"}
    synced = (server.root / "local" / first / "synced_remote.lst").read_text().splitlines()[1:]
    assert synced == [YESTERDAY]
    server.assert_next_run_is_whole()


@needs_rsync
def test_a_stop_while_the_remote_is_listed_removes_nothing_there(server):
    """The list of what is on the remote is not complete then."""
    first, _ = server.names
    server.rsync_waits_on("*--list-only*")
    server.run_and_stop()
    assert server.steps(first)["sync"] == STOPPED_STEP
    assert server.snapshots("remote", first) == {YESTERDAY: "one"}
    server.assert_next_run_is_whole()


@needs_rsync
def test_a_stop_during_the_space_count_leaves_the_run_a_success(server, monkeypatch):
    first, second = server.names
    stop = StopSignal()
    count = task_module.count_task

    def stopped_count(*args, **kwargs):
        stop.stop()
        return count(*args, **kwargs)

    monkeypatch.setattr(task_module, "count_task", stopped_count)
    server.run(stop)
    monkeypatch.setattr(task_module, "count_task", count)

    assert server.last_run(first)["success"] and not server.last_run(first)["stopped"]
    assert server.steps(first) == {"backup": True, "retention": True, "sync": True,
                                   "space": STOPPED_SPACE}
    assert len(get_task_history(server.root / "log.db", second)) == 1
    server.assert_next_run_is_whole()


@needs_rsync
def test_a_stop_during_the_before_backup_command_copies_nothing(server):
    first, _ = server.names
    server.tasks[0]["before_backup"] = f"touch {server.waiting}; sleep 30"
    server.write_config()
    server.run_and_stop()
    assert server.steps(first)["backup"] == STOPPED_STEP
    assert server.snapshots("local", first) == {YESTERDAY: "one"}
    server.tasks[0].pop("before_backup")
    server.write_config()
    server.assert_next_run_is_whole()


@needs_rsync
def test_a_task_that_failed_before_the_stop_is_still_reported(server):
    first, second = server.names
    shutil.rmtree(server.tasks[0]["dir_source"])
    server.rsync_waits_on(f"*/source/{second}*")
    server.run_and_stop()
    assert server.reports == [[first]]
    assert not server.last_run(first)["stopped"]
    assert server.last_run(second)["stopped"]


# --- The database, the figures and the weekly summary ------------------------

def _stopped(name: str = "t0") -> dict:
    return {**make_task_status(name, False, [
        make_step("backup", True), make_step("retention", True),
        {**make_step("sync", False), "skip_reason": STOPPED_STEP},
        {**make_step("space", False), "skip_reason": NOT_RUN_STEP}]), "stopped": True}


def test_a_stopped_run_is_neither_a_success_nor_a_failure(tmp_path):
    path = tmp_path / "log.db"
    with LogDB(str(path)) as db:
        db.add_task_run(_stopped())
        assert db.get_tasks_last_success() == {}
        assert get_summary(path, "t0")["success_rate"] is None
        db.add_task_run(make_task_status("t0"))
        assert "t0" in db.get_tasks_last_success()
    assert {k: v for k, v in get_summary(path).items() if k.endswith("_runs")} == {
        "total_runs": 2, "successful_runs": 1, "failed_runs": 0, "stopped_runs": 1,
        "has_runs": True}
    assert get_summary(path, "t0")["success_rate"] == 100


def test_a_database_from_before_this_is_read_and_gets_the_column(tmp_path):
    path = tmp_path / "log.db"
    with LogDB(str(path)) as db:
        db.add_task_run(make_task_status("t0"))
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE task_run DROP COLUMN stopped")
    assert get_summary(path)["stopped_runs"] == 0
    assert get_task_history(path)[0]["stopped"] is False
    with LogDB(str(path)) as db:
        db.add_task_run(_stopped())
    assert get_summary(path)["stopped_runs"] == 1


def test_the_weekly_summary_counts_a_stopped_run_apart(db):
    now = time.time()
    db.add_task_run(_stopped())
    db.add_task_run(make_task_status("t0"))
    summary = summarise(db, ["t0"], now - 100, now + 100)
    assert summary["problems"] == []
    assert summary["tasks"][0]["ok"]
    assert subject(summary) == "Weekly back-up summary · 1 succeeded, 1 stopped"
    text = compose(summary, "a@b", "c@d").get_payload()[0].get_payload(decode=True).decode()
    assert "1 of 2 runs succeeded (1 stopped)" in text


# --- The web app -------------------------------------------------------------

def test_the_run_state_of_a_stopped_backup():
    rs = RunState()
    rs.start("a, b", tasks=["a", "b"])
    assert rs.snapshot()["stoppable"]
    rs.task_started("a", 1, 2)
    rs.step_running("backup")
    rs.stop_requested()
    assert rs.snapshot()["stopping"]
    rs.step_done("backup", success=False, stopped=True)
    rs.task_ended("a", success=False, stopped=True)
    rs.finish(success=True, stopped=True)
    snap = rs.snapshot()
    assert snap["stopped"] and not snap["stoppable"]
    assert snap["steps"][0]["state"] == "stopped"
    assert snap["results"] == {"a": None}
    rs.start("a", kind="restore")
    assert not rs.snapshot()["stoppable"] and not rs.snapshot()["stopped"]


@pytest.fixture()
def stoppable_backup(app, monkeypatch):
    """A backup of the web app that goes on until it is stopped."""
    def fake(app, config_path, settings, task_name=None, progress_file=None, stop=None):
        _wait_for(lambda: stop.asked)

    monkeypatch.setattr(runs, "_run_with_live_output", fake)
    threads = []

    def start():
        threads.append(threading.Thread(target=runs.run_backup, args=(app, "t0")))
        threads[-1].start()
        _wait_for(lambda: runs._current_backup is not None)
        return threads[-1]

    yield start
    runs.stop_run()
    for thread in threads:
        thread.join(10)


@pytest.mark.parametrize("page", ["progress", "dashboard"])
def test_both_pages_stop_the_run_they_show(client, stoppable_backup, page):
    thread = stoppable_backup()
    html = client.get("/progress/" if page == "progress" else "/dashboard/").get_data(as_text=True)
    form = re.search(r'<form method="post" action="/progress/stop".*?</form>', html, re.S)[0]
    fields = dict(re.findall(r'name="(run|from)" value="([^"]*)"', form))
    assert fields["run"] == state.run
    assert "hidden>" not in form.split("<input", 1)[0]
    answer = client.post("/progress/stop", data=fields)
    assert answer.location.endswith("/progress/" if page == "progress" else "/dashboard/")
    thread.join(10)
    assert state.snapshot()["stopped"]
    assert "Stopped" in client.get("/progress/").get_data(as_text=True)


def test_a_late_click_does_not_stop_the_next_run(client, stoppable_backup):
    first = stoppable_backup()
    run = state.run
    client.post("/progress/stop", data={"run": run})
    first.join(10)
    second = stoppable_backup()
    client.post("/progress/stop", data={"run": run})
    assert not state.snapshot()["stopping"] and second.is_alive()


def test_stopping_needs_a_login_and_a_run(app, client):
    assert not runs.stop_run()
    page = client.post("/progress/stop", follow_redirects=True).get_data(as_text=True)
    assert "Nothing was stopped" in page


def test_the_history_and_dashboard_show_a_stopped_run(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.add_task_run(_stopped())
    history = client.get("/dashboard/history").get_data(as_text=True)
    assert history.count('<span class="badge bg-secondary">Stopped</span>') == 2
    assert STOPPED_STEP in history and NOT_RUN_STEP in history
    assert "table-danger" not in history and "Interrupted" not in history
    dashboard = client.get("/dashboard/").get_data(as_text=True)
    assert "Stopped after" in dashboard and "Before it:" not in dashboard
    assert "<strong>1</strong> stopped" in history and "Success rate" not in history


# --- run_status.js -----------------------------------------------------------

_SCRIPT = Path(__file__).parent.parent / "src" / "web" / "static" / "js" / "run_status.js"
_ENGLISH = Path(__file__).parent / "js" / "english.js"


def _js(expression: str, snap: dict):
    done = subprocess.run(
        ["node", "-r", str(_ENGLISH), "-e", f"const R = require({json.dumps(str(_SCRIPT))});"
                       f"const snap = {json.dumps(snap)};"
                       f"console.log(JSON.stringify({expression}))"],
        capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_says_what_a_stop_does_and_did():
    snap = {"active": True, "kind": "backup", "tasks": ["a", "b", "c"], "results": {"a": True},
            "task": {"name": "b", "index": 2, "total": 3}, "steps": []}
    for step, words in (("backup", "snapshot of b that is being made is removed"),
                        ("retention", "finishes first"),
                        ("sync", "stays on the local store"),
                        ("space", "is complete")):
        question = _js("R.stopQuestion(snap)",
                       {**snap, "steps": [{"name": step, "state": "running"}]})
        assert words in question and "This task does not run: c." in question
    assert "only reads" in _js("R.stopQuestion(snap)", {"kind": "check"})

    ended = {**snap, "active": False, "success": True, "stopped": True}
    assert _js("R.outcome(snap)", {**ended, "results": {"a": True, "b": None}}) == {
        "ok": False, "stopped": True, "text": "Stopped: 1 of 3 tasks finished"}
    failed = _js("R.outcome(snap)", {**ended, "results": {"a": False, "b": None}})
    assert not failed.get("stopped") and "a" in failed["text"]

    # A check: of one snapshot, and the monthly one
    check = {**ended, "kind": "check"}
    assert _js("R.outcome(snap)", {**check, "tasks": [], "results": {}}) == {
        "ok": False, "stopped": True, "text": "Stopped: no fault found so far"}
    assert _js("R.outcome(snap)", {**check, "results": {"a": True, "b": None}}) == {
        "ok": False, "stopped": True,
        "text": "Stopped: 1 of 3 tasks checked, no fault found so far"}
    fault = _js("R.outcome(snap)", {**check, "success": False, "results": {"a": False, "b": None}})
    assert not fault.get("stopped") and fault["text"].startswith("Faults found")


# --- A removal that is cut short, by a restart rather than by Stop -----------

def _script(name: str, task: Path, *args: str, path: str | None = None):
    script = Path(task_module.__file__).parent / name
    env = {**os.environ, **({"PATH": f"{path}{os.pathsep}{os.environ['PATH']}"} if path else {})}
    return subprocess.run(["bash", str(script), task.name, str(task.parent), *args],
                          env=env, capture_output=True, text=True)


def _old_snapshot(tmp_path: Path) -> tuple[Path, Path]:
    """A task folder with a snapshot no rule keeps, with a read-only folder."""
    task = tmp_path / "local" / f"Task-{tmp_path.name}"
    for day in ("2001-01-01", TODAY):
        (task / day / "sub").mkdir(parents=True)
        (task / day / "sub" / "b").write_text("b")
        (task / day / "sub").chmod(0o555)
    source = tmp_path / "source"
    shutil.copytree(task / TODAY, source)
    return task, source


@needs_rsync
def test_a_retention_that_is_cut_short_leaves_nothing_that_looks_whole(tmp_path):
    task, source = _old_snapshot(tmp_path)
    fakes = tmp_path / "bin"
    fakes.mkdir()
    (fakes / "rm").write_text('#!/bin/sh\ncase "$*" in *2001*) kill -9 $PPID ;; esac\n')
    (fakes / "rm").chmod(0o755)
    assert _script("delete_old_backups.sh", task, path=str(fakes)).returncode != 0
    assert sorted(p.name for p in task.glob("[0-9]*")) == [TODAY]
    assert (task / ".in-progress-2001-01-01").is_dir()

    assert _script("backup.sh", task, str(source)).returncode == 0
    assert [p.name for p in task.iterdir() if p.is_dir()] == [TODAY]


@needs_rsync
def test_read_only_folders_stop_neither_the_retention_nor_a_second_backup(tmp_path):
    task, source = _old_snapshot(tmp_path)
    assert _script("delete_old_backups.sh", task).returncode == 0
    assert _script("backup.sh", task, str(source)).returncode == 0
    assert [p.name for p in task.iterdir() if p.is_dir()] == [TODAY]
