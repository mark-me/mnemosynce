"""A scheduled run that did not happen is found, shown and offered to run.

Covers the fire times in the time the server was down, the heartbeat, a run
the scheduler would start too late, the warning on the dashboard with Run now
and Dismiss, and that nothing starts on its own.
"""

import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import yaml
from apscheduler.events import EVENT_JOB_MAX_INSTANCES, EVENT_JOB_MISSED
from apscheduler.schedulers.background import BackgroundScheduler

from backup_server.database import LogDB
from web import missed_runs
from web.missed_runs import (
    HEARTBEAT_FILE,
    find_missed_runs,
    last_fire_time,
    read_heartbeat,
    start_watching,
)


def _ts(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()


def _schedule(app, cron="0 4 * * *", tasks=("t0", "t1")):
    config = app.config["CONFIG_PATH"]
    raw = yaml.safe_load(config.read_text())
    raw["schedule"] = {"cron": cron, "enabled": True}
    raw["tasks"] = [t for t in raw["tasks"] if t["name"] in tasks]
    config.write_text(yaml.dump(raw))


def _db(app):
    return LogDB(str(app.config["DB_PATH"]))


# --- fire times -------------------------------------------------------------------


def test_the_last_fire_time_in_the_window():
    assert last_fire_time("0 4 * * *", _ts("2026-12-01T03:00"), _ts("2026-12-03T12:00")) == _ts(
        "2026-12-03T04:00")


def test_no_fire_time_in_the_window():
    assert last_fire_time("0 4 * * *", _ts("2026-12-01T05:00"), _ts("2026-12-02T03:59")) is None


def test_a_fire_time_at_the_last_heartbeat_does_not_count():
    """The server was still up then, so the scheduler had it."""
    assert last_fire_time("0 4 * * *", _ts("2026-12-01T04:00"), _ts("2026-12-01T05:00")) is None


def test_a_month_of_every_minute_is_counted_quickly():
    begin = time.monotonic()
    fire = last_fire_time("* * * * *", _ts("2026-11-01T00:00"), _ts("2026-12-01T00:00"))
    assert fire == _ts("2026-12-01T00:00")
    assert time.monotonic() - begin < 30


# --- what the server missed while it was down ---------------------------------------


def test_a_run_in_the_downtime_is_missed_once_per_task(app):
    _schedule(app)
    missed = find_missed_runs(app, _ts("2026-12-01T03:00"), _ts("2026-12-03T12:00"))
    assert missed == ["t0", "t1"]
    with _db(app) as db:
        runs = db.missed_runs()
    assert [(r["task"], r["dt"], r["reason"]) for r in runs] == [
        ("t0", _ts("2026-12-03T04:00"), "down"), ("t1", _ts("2026-12-03T04:00"), "down")]


def test_a_task_that_started_after_the_fire_time_did_not_miss_it(app):
    """It started before the server went down: interrupted, not missed."""
    _schedule(app)
    with _db(app) as db:
        db.open_run({"name": "t0", "dt_task_start": _ts("2026-12-03T04:00"), "steps": []})
    assert find_missed_runs(app, _ts("2026-12-03T03:59"), _ts("2026-12-03T05:00")) == ["t1"]


def test_without_a_schedule_nothing_is_missed(app):
    assert find_missed_runs(app, _ts("2026-12-01T03:00"), _ts("2026-12-03T12:00")) == []


def test_finding_the_same_run_again_adds_nothing(app):
    _schedule(app, tasks=("t0",))
    window = (_ts("2026-12-01T03:00"), _ts("2026-12-03T12:00"))
    assert find_missed_runs(app, *window) == ["t0"]
    assert find_missed_runs(app, *window) == []


def test_a_later_miss_of_the_same_task_replaces_the_earlier_warning(app):
    _schedule(app, tasks=("t0",))
    find_missed_runs(app, _ts("2026-12-01T03:00"), _ts("2026-12-01T12:00"))
    find_missed_runs(app, _ts("2026-12-02T03:00"), _ts("2026-12-02T12:00"))
    with _db(app) as db:
        assert [r["dt"] for r in db.missed_runs()] == [_ts("2026-12-02T04:00")]


# --- startup ------------------------------------------------------------------------


@pytest.fixture()
def sched():
    s = BackgroundScheduler(timezone="UTC")
    yield s
    if missed_runs._listener is not None:
        s.remove_listener(missed_runs._listener)
        missed_runs._listener = None


def test_startup_uses_the_heartbeat_then_keeps_it(app, sched):
    _schedule(app, cron="* * * * *", tasks=("t0",))
    data_root = app.config["DATA_ROOT"]
    (data_root / HEARTBEAT_FILE).write_text(f"{time.time() - 600:.0f}\n")
    with _db(app) as db:
        db.open_run({"name": "t1", "dt_task_start": time.time() - 900, "steps": []})

    start_watching(app, sched)

    with _db(app) as db:
        assert [r["task"] for r in db.missed_runs()] == ["t0"]
        assert [n["kind"] for n in db.unreported_notices()] == ["interrupted", "missed"]
    assert read_heartbeat(data_root) > time.time() - 5
    assert sched.get_job("heartbeat") is not None
    assert not any(job.id.startswith("backup_task_") for job in sched.get_jobs())


def test_the_first_start_without_a_heartbeat_finds_nothing(app, sched):
    _schedule(app, cron="* * * * *", tasks=("t0",))
    start_watching(app, sched)
    with _db(app) as db:
        assert db.missed_runs() == []
    assert read_heartbeat(app.config["DATA_ROOT"]) is not None


def test_a_run_the_scheduler_would_start_too_late_is_missed(app):
    scheduled = datetime(2026, 12, 3, 4, 0, tzinfo=UTC)
    for job_id in ("backup_task_t3", "heartbeat"):
        missed_runs.on_job_not_run(app, SimpleNamespace(
            code=EVENT_JOB_MISSED, job_id=job_id, scheduled_run_time=scheduled))
    with _db(app) as db:
        assert [(r["task"], r["reason"]) for r in db.missed_runs()] == [("t3", "late")]


# --- a run skipped because the task's previous run is still going (#90) ---------------


def _skipped(app, task, *times):
    missed_runs.on_job_not_run(app, SimpleNamespace(
        code=EVENT_JOB_MAX_INSTANCES, job_id=f"backup_task_{task}",
        scheduled_run_times=[datetime.fromtimestamp(_ts(t), UTC) for t in times]))


@pytest.fixture()
def running(monkeypatch):
    """A run of tasks t0 and t1 is going."""
    from web.run_state import state

    state.start(task_name="t0, t1", tasks=["t0", "t1"])
    yield
    state.finish(success=True)


def test_a_run_skipped_while_the_task_runs_is_missed_as_busy(app, running):
    _skipped(app, "t0", "2026-12-03T05:00")
    with _db(app) as db:
        assert [(r["task"], r["dt"], r["reason"]) for r in db.missed_runs()] == [
            ("t0", _ts("2026-12-03T05:00"), "busy")]


def test_a_run_skipped_while_another_task_runs_is_missed_as_queued(app, running):
    _skipped(app, "t5", "2026-12-03T05:00")
    with _db(app) as db:
        assert [r["reason"] for r in db.missed_runs()] == ["queued"]


def test_the_dashboard_and_the_report_say_why(app, client, running):
    from backup_server.email_report import describe_notices

    _skipped(app, "t0", "2026-12-03T05:00")
    html = client.get("/dashboard/").get_data(as_text=True)
    assert "the previous run of the task was still going" in html
    with _db(app) as db:
        lines = describe_notices(db.unreported_notices())
    assert lines[0]["text"].endswith("did not run: the previous run of the task was still going")


def test_the_scheduler_reports_a_run_it_skips(app, sched):
    """A real scheduler, whose job for a task is still running when it fires again."""
    import threading

    start_watching(app, sched)
    release, started = threading.Event(), threading.Event()

    def long_run():
        started.set()
        release.wait(10)

    sched.start()
    try:
        sched.add_job(long_run, "interval", seconds=1, id="backup_task_t0")
        assert started.wait(5)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with _db(app) as db:
                if db.missed_runs():
                    break
            time.sleep(0.1)
    finally:
        release.set()
        sched.shutdown(wait=True)
    with _db(app) as db:
        assert [(r["task"], r["reason"]) for r in db.missed_runs()] == [("t0", "queued")]


# --- the dashboard --------------------------------------------------------------------


def test_the_dashboard_warns_once_for_tasks_that_share_a_schedule(app, client):
    _schedule(app)
    find_missed_runs(app, _ts("2026-12-01T03:00"), _ts("2026-12-03T12:00"))

    html = client.get("/dashboard/").get_data(as_text=True)

    assert html.count("data-missed-run") == 1
    assert "The backup of 2026-12-03 04:00 UTC did not run: the server was not running." in html
    assert "Tasks: t0, t1" in html
    assert '<input type="hidden" name="task" value="t0"><input type="hidden" name="task" ' \
           'value="t1">' in html


def test_run_now_starts_the_tasks_of_the_missed_schedule(app, client, slow_backup):
    started, release, calls = slow_backup
    resp = client.post("/schedule/run-now", data={"task": ["t0", "t1"]})
    assert resp.status_code == 302
    assert started.wait(5)
    assert calls == [["t0", "t1"]]
    release.set()


def test_the_warning_goes_when_the_task_ran(app, client):
    _schedule(app, tasks=("t0",))
    find_missed_runs(app, _ts("2026-12-01T03:00"), _ts("2026-12-03T12:00"))
    with _db(app) as db:
        db.add_task_run({"name": "t0", "dt_task_start": time.time(), "dt_task_end": time.time(),
                         "success": True, "steps": [{"step": "backup", "success": True,
                                                     "dt_start": time.time()}]})
    assert "data-missed-run" not in client.get("/dashboard/").get_data(as_text=True)


def test_the_warning_goes_when_dismissed(app, client):
    _schedule(app, tasks=("t0",))
    find_missed_runs(app, _ts("2026-12-01T03:00"), _ts("2026-12-03T12:00"))
    with _db(app) as db:
        ids = [r["id"] for r in db.missed_runs()]

    resp = client.post("/dashboard/missed/dismiss", data={"id": ids})

    assert resp.status_code == 302
    assert "data-missed-run" not in client.get("/dashboard/").get_data(as_text=True)
    with _db(app) as db:
        # Dismissed on the dashboard, still for the next report
        assert [n["task"] for n in db.unreported_notices()] == ["t0"]


def test_a_task_no_longer_in_the_config_gets_no_run_now(app, client):
    with _db(app) as db:
        db.add_missed_run("gone", _ts("2026-12-03T04:00"), "down")
    html = client.get("/dashboard/").get_data(as_text=True)
    assert "data-missed-run" in html
    assert 'aria-label="Run the backup of 2026-12-03 04:00 UTC now"' not in html
