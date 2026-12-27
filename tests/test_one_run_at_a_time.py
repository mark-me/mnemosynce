"""One run at a time, and stopping the right one (#351).

Backups, checks and restores share the run state and the stores, so only one goes at a time.
These tests record how that works for every kind of run and every way to start one:

- A scheduled run waits for the one that is going, and a button refuses.
- A run gives back its place however it ends.
- Stopping reaches the run that was meant, and never the one after it.
- What a restart interrupted is closed, for a backup, a check and a restore.

The runs are real up to the work itself: the backup engine, ``Check.run`` and ``Restore.run``
are stand-ins that wait until the test lets them go.
"""

from __future__ import annotations

import ast
import logging
import re
import threading
import time
from collections import Counter
from pathlib import Path

import pytest
import yaml
from apscheduler.schedulers.background import BackgroundScheduler

import backup_server.main as engine
from backup_server.check import REMOTE, SOURCE, Check
from backup_server.database import LogDB
from backup_server.restore import Restore
from backup_server.trial import Trial
from web import missed_runs, monthly_check, run_kinds, runs, scheduler
from web.dashboard_data import get_task_history
from web.run_state import state

SNAP = "2026-12-24"
KINDS = ("backup", "check", "restore", "monthly check", "trial")
# A message the web UI knows, for the stand-ins to make their status with
REFUSED = ("A run of task 'docs' is going, from the command line: nothing was %s. Try again "
           "when it has finished.")
STOPPABLE = ("backup", "check", "monthly check", "trial")
BUTTONS = {
    "backup": ("/schedule/run-now", {}),
    "check": (f"/snapshots/docs/{SNAP}/check", {"against": "source"}),
    "trial": ("/trials/task/docs", {}),
    "restore": (f"/snapshots/docs/{SNAP}/restore", {"path": "letter.txt", "mode": "keep"}),
}


def _wait_for(condition, seconds: float = 10) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.01)


class Bench:
    """Starts runs of each kind, and keeps what went on in them."""

    def __init__(self, app, store, source):
        self.app, self.store, self.source = app, store, source
        self.begun: list[str] = []      # the kinds, in the order their work began
        self.stopped: list[bool] = []   # whether each was asked to stop, as its work ended
        self.going = self.most = 0
        self.let_go = threading.Event()
        self.error: Exception | None = None
        self.work = 0.0                 # how long the work takes at least
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []

    def body(self, kind: str, asked) -> None:
        """The work of a run: waits until the test lets it go, or it is stopped."""
        with self._lock:
            self.begun.append(kind)
            self.going += 1
            self.most = max(self.most, self.going)
        try:
            time.sleep(self.work)
            _wait_for(lambda: self.let_go.is_set() or asked())
            if self.error:
                raise self.error
        finally:
            with self._lock:
                self.stopped.append(asked())
                self.going -= 1

    def run(self, kind: str) -> None:
        """Run one of *kind* to its end, as its schedule does; a restore has none, and
        reserves its place first, as its button does."""
        if kind == "backup":
            runs.run_backup(self.app, "docs")
        elif kind == "monthly check":
            monthly_check.run_monthly_check(self.app)
        elif kind == "trial":
            runs.run_trials(self.app, [self.trial()], reserved=False)
        elif kind == "check":
            check = Check(task="docs", snapshot=SNAP, against=SOURCE,
                          task_dir=self.store / "docs", dir_source=str(self.source),
                          dir_remote="/r")
            runs.run_checks(self.app, [check], reserved=False)
        else:
            _wait_for(runs.try_reserve_run)
            place = self.store / "docs" / SNAP / "letter.txt"
            runs.run_restore(self.app, Restore(
                task="docs", snapshot=SNAP, path="letter.txt", place=place,
                dir_source=str(self.source)), self.store / "docs")

    def trial(self) -> Trial:
        return Trial("docs", self.store, "/r", self.app.config["DB_PATH"].parent)

    def start(self, kind: str) -> threading.Thread:
        thread = threading.Thread(target=self.run, args=(kind,), daemon=True)
        self._threads.append(thread)
        thread.start()
        return thread

    def start_and_wait(self, kind: str) -> threading.Thread:
        """Start one, and wait until its work has begun."""
        before = len(self.begun)
        thread = self.start(kind)
        _wait_for(lambda: len(self.begun) > before)
        return thread

    def end(self) -> None:
        self.let_go.set()
        for thread in self._threads:
            thread.join(10)
            assert not thread.is_alive()
        _wait_for(lambda: not runs.is_run_active())


@pytest.fixture
def bench(app, client, tmp_path, monkeypatch):
    store, remote, source = (tmp_path / name for name in ("store", "remote", "source"))
    source.mkdir()
    for task in ("docs", "photos"):
        for place in (store, remote):
            (place / task / SNAP).mkdir(parents=True)
            (place / task / SNAP / "letter.txt").write_text("a letter")
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(store), "dir_backup_remote": str(remote),
        "tasks": [{"name": name, "dir_source": str(source)} for name in ("docs", "photos")],
    }))
    bench = Bench(app, store, source)

    def backup(stop=None, **_):
        bench.body("backup", lambda: stop.asked)

    def check(self, total=None, on_count=None):
        bench.body("monthly check" if self.monthly else "check", self._stop.is_set)
        stopped = self._stop.is_set()  # a check that was stopped did not succeed
        return {**self.refuse(REFUSED % "checked"), "success": not stopped,
                "completed": not stopped, "stopped": stopped, "message": None}

    def restore(self, total=None, on_count=None):
        bench.body("restore", lambda: False)
        return {**self.refuse(REFUSED % "restored"), "success": True, "message": None}

    def trial(self):
        bench.body("trial", lambda: self._stop.asked)
        stopped = self._stop.asked
        return {"success": not stopped, "completed": not stopped, "stopped": stopped,
                "nothing": False, "faults": 0, "message": None}

    monkeypatch.setattr(engine, "main", backup)
    monkeypatch.setattr(Check, "run", check)
    monkeypatch.setattr(Restore, "run", restore)
    monkeypatch.setattr(Trial, "run", trial)
    monkeypatch.setattr(monthly_check, "trials", lambda *_args, **_more: [])
    monkeypatch.setattr(run_kinds, "tell_checks", lambda app, statuses: False)
    yield bench
    bench.error = None
    bench.end()


# --- two never go at once ----------------------------------------------------


@pytest.mark.parametrize("scheduled", ["backup", "monthly check"])
@pytest.mark.parametrize("going", KINDS)
def test_a_scheduled_run_waits_for_the_one_that_is_going(bench, going, scheduled):
    bench.start_and_wait(going)
    shown = state.run
    bench.start(scheduled)
    time.sleep(0.1)
    assert bench.begun == [going]
    assert state.run == shown and state.snapshot()["active"]  # the page keeps the first
    bench.end()
    # The monthly check is one run with a check for each of the two tasks
    count = {"monthly check": 2}
    assert bench.begun == [going] * count.get(going, 1) + [scheduled] * count.get(scheduled, 1)
    assert bench.most == 1


@pytest.mark.parametrize("button", BUTTONS)
@pytest.mark.parametrize("going", KINDS)
def test_a_button_is_refused_while_a_run_is_going(bench, client, going, button):
    bench.start_and_wait(going)
    shown = state.run
    url, data = BUTTONS[button]
    assert client.post(url, data=data).status_code == 302
    time.sleep(0.05)
    assert bench.begun == [going] and state.run == shown
    bench.end()
    assert set(bench.begun) == {going}  # nor does it start later


def test_everything_started_at_once_goes_one_by_one(bench, app):
    bench.work = 0.02
    bench.let_go.set()
    scheduled = ["backup"] * 3 + ["monthly check"] * 2
    barrier = threading.Barrier(len(scheduled) + len(BUTTONS))

    def by_schedule(kind):
        barrier.wait()
        bench.run(kind)

    def by_button(url, data):
        barrier.wait()
        app.test_client().post(url, data=data)

    threads = [threading.Thread(target=by_schedule, args=(kind,)) for kind in scheduled]
    threads += [threading.Thread(target=by_button, args=button) for button in BUTTONS.values()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
        assert not thread.is_alive()
    bench.end()
    assert bench.most == 1
    begun = Counter(bench.begun)
    assert begun["monthly check"] == 4 and begun["backup"] >= 3  # none that waits is dropped


# --- the place is given back -------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("ending", ["done", "stopped", "an error", "an error before it starts"])
def test_a_run_gives_back_its_place_however_it_ends(bench, monkeypatch, kind, ending):
    if (kind, ending) == ("restore", "stopped"):
        pytest.skip("a restore cannot be stopped")
    handlers = list(logging.getLogger("backup_server").handlers)
    if ending == "an error before it starts":
        with monkeypatch.context() as patch:
            patch.setattr(state, "start", lambda *a, **k: 1 / 0)
            with pytest.raises(ZeroDivisionError):
                bench.run(kind)
        assert bench.begun == []
    else:
        thread = bench.start_and_wait(kind)
        if ending == "stopped":
            assert runs.stop_run()
        elif ending == "an error":
            bench.error = RuntimeError("by the test")
        if ending != "stopped":
            bench.let_go.set()
        thread.join(10)
        assert not state.snapshot()["active"]
        # A run that was stopped is no failure
        snap = state.snapshot()
        assert snap["success"] is (ending in ("done", "stopped"))
        assert snap["stopped"] is (ending == "stopped")
    assert not runs.is_run_active()
    assert not runs.stop_run()  # nothing is left to stop
    assert logging.getLogger("backup_server").handlers == handlers

    # The next one goes as if nothing happened
    bench.error = None
    bench.let_go.set()
    bench.run("backup")
    assert bench.begun[-1] == "backup" and bench.stopped[-1] is False
    assert state.snapshot()["success"] and not state.snapshot()["stopped"]


@pytest.mark.parametrize("button", BUTTONS)
def test_a_button_that_cannot_start_its_run_gives_back_the_place(bench, client, monkeypatch,
                                                                 button):
    def no_thread(self):
        raise RuntimeError("can't start new thread")

    url, data = BUTTONS[button]
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", no_thread)
        with pytest.raises(RuntimeError, match="new thread"):
            client.post(url, data=data)
    assert not runs.is_run_active()


# --- stopping ----------------------------------------------------------------


@pytest.mark.parametrize("scheduled", ["backup", "monthly check"])
@pytest.mark.parametrize("going", STOPPABLE)
def test_a_stop_reaches_the_run_that_is_going_and_not_the_one_that_waits(bench, going, scheduled):
    first = bench.start_and_wait(going)
    stopped_run = state.run
    bench.start(scheduled)
    assert runs.stop_run(stopped_run)
    first.join(10)
    _wait_for(lambda: len(bench.begun) == 2)
    assert bench.begun == [going, scheduled]  # of a monthly check, the second task is not checked
    assert bench.stopped == [True]
    # A click on the page that showed the first
    assert not runs.stop_run(stopped_run)
    assert not state.snapshot()["stopping"]
    bench.end()
    assert not any(bench.stopped[1:])


def test_a_restore_is_not_stopped_and_neither_is_what_waits_for_it(bench):
    bench.start_and_wait("restore")
    bench.start("backup")
    assert not runs.stop_run()
    assert not runs.stop_run(state.run)
    assert not state.snapshot()["stopping"]
    bench.end()
    assert bench.begun == ["restore", "backup"] and bench.stopped == [False, False]


def test_a_stop_asked_twice_is_one_stop(bench):
    thread = bench.start_and_wait("check")
    check_run = state.run
    runs.stop_run(check_run)
    runs.stop_run(check_run)
    thread.join(10)
    bench.let_go.set()
    bench.run("check")
    assert bench.stopped == [True, False]


@pytest.mark.parametrize("moment, checked", [
    ("close_open_checks", 0),   # shown, and no task has begun
    ("start_check", 1),         # the first task is about to begin: it ends at once
    ("end_check", 1),           # between the first task and the second
])
def test_a_stop_at_any_moment_ends_the_monthly_check(bench, monkeypatch, moment, checked):
    real, answers = getattr(LogDB, moment), []

    def stopped_meanwhile(self, *args, **kwargs):
        if not answers:
            assert state.snapshot()["stoppable"]
            answers.append(runs.stop_run(state.run))
            assert state.snapshot()["stopping"]
        return real(self, *args, **kwargs)

    monkeypatch.setattr(LogDB, moment, stopped_meanwhile)
    bench.let_go.set()
    bench.run("monthly check")
    assert answers == [True]
    assert len(bench.begun) == checked
    snap = state.snapshot()
    # Not every task was checked, and none has a fault
    assert not snap["active"] and snap["success"] and snap["stopped"]
    assert snap["results"] == ({"docs": moment == "end_check" or None} if checked else {})
    # The next one checks every task again
    bench.begun.clear()
    bench.run("monthly check")
    assert len(bench.begun) == 2
    snap = state.snapshot()
    assert snap["success"] and not snap["stopped"]


@pytest.mark.parametrize("first, second, success, stopped, results", [
    # The first task had a fault, or was not checked, before the stop
    ({"faults": 1, "completed": True}, {"stopped": True}, False, True,
     {"docs": False, "photos": None}),
    ({}, {"stopped": True}, False, True, {"docs": False, "photos": None}),
    # The check that was stopped had found a fault by then
    ({"success": True}, {"stopped": True, "faults": 2}, False, True,
     {"docs": True, "photos": False}),
    ({"success": True}, {"stopped": True}, True, True, {"docs": True, "photos": None}),
    # Stop came when the last one was as good as done
    ({"success": True}, {"success": True}, True, False, {"docs": True, "photos": True}),
])
def test_a_fault_before_the_stop_still_counts(bench, monkeypatch, first, second, success, stopped,
                                              results):
    answers = [first, second]

    def check(self, total=None, on_count=None):
        if len(answers) == 1:
            assert runs.stop_run()
        return {**self.refuse(REFUSED % "checked"), **answers.pop(0)}

    monkeypatch.setattr(Check, "run", check)
    bench.run("monthly check")
    snap = state.snapshot()
    assert (snap["success"], snap["stopped"], snap["results"]) == (success, stopped, results)


def test_a_stop_after_the_last_task_was_checked_stops_nothing(bench, monkeypatch):
    real, answers = LogDB.end_check, []

    def stopped_meanwhile(self, *args):
        if len(bench.begun) == 2:
            answers.append(runs.stop_run(state.run))
        return real(self, *args)

    monkeypatch.setattr(LogDB, "end_check", stopped_meanwhile)
    bench.let_go.set()
    bench.run("monthly check")
    assert answers == [False]
    assert state.snapshot()["success"] and not state.snapshot()["stopping"]


# --- a restart ---------------------------------------------------------------


def test_a_restart_closes_what_was_going_of_every_kind(bench, app, monkeypatch):
    now = time.time()
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.open_run({"name": "docs", "dt_task_start": now - 30, "steps": []})
        db.start_check("docs", now - 20, SNAP, REMOTE)
        db.start_restore("docs", now - 10, SNAP, "letter.txt", "/x", "replace")
        db.trials.start("docs", now - 5)
    planner = BackgroundScheduler(timezone="UTC")  # not started: it runs nothing
    monkeypatch.setattr(scheduler, "get_scheduler", lambda: planner)
    try:
        scheduler.init_scheduler(app)
    finally:
        planner.remove_listener(missed_runs._listener)
        missed_runs._listener = None
    history = get_task_history(app.config["DB_PATH"])
    assert sorted(run["kind"] for run in history) == ["backup", "check", "restore", "trial"]
    assert all(run["interrupted"] and not run["success"] for run in history)
    assert not any(run.get("going") for run in history)
    assert not runs.is_run_active()


def test_a_restart_closes_the_others_when_one_cannot_be(bench, app, monkeypatch):
    """What cannot be closed is logged, and does not keep the app from starting."""
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.start_check("docs", time.time(), SNAP, REMOTE)
    monkeypatch.setattr(LogDB, "close_open_restores", lambda self: 1 / 0)
    runs.close_open_restores(app)
    runs.close_open_jobs(app)
    (run,) = get_task_history(app.config["DB_PATH"])
    assert run["interrupted"]


# --- planning and running apart ----------------------------------------------

WEB = Path(runs.__file__).parent


def test_running_knows_nothing_of_planning():
    used = set()
    for node in ast.walk(ast.parse((WEB / "runs.py").read_text())):
        if isinstance(node, ast.Import):
            used |= {name.name for name in node.names}
        elif isinstance(node, ast.ImportFrom):
            used |= {node.module} | {f"{node.module}.{name.name}" for name in node.names}
    assert "web.run_state" in used and "web.scheduler" not in used
    assert not any(name.startswith(("flask", "apscheduler")) for name in used)


def test_the_locks_are_used_only_where_they_are():
    private = {"runs.py": r"_run_lock|_stop_lock|_current_backup|_current_job|_jobs_left|"
                          r"_stop_jobs",
               "scheduler.py": r"_config_lock"}
    for home, names in private.items():
        users = {path.name for path in WEB.rglob("*.py")
                 if re.search(rf"\b({names})\b", path.read_text())}
        assert users == {home}
