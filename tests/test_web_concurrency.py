"""Tests for the web app under gunicorn's threaded worker.

Covers:

- One backup at a time: "Run now" reserves the run slot atomically and is
  refused while any run (scheduled or manual) holds it; scheduled runs wait
  for the slot instead of overlapping.
- ``save_schedule`` keeps every change when called from several threads.
- The progress stream cap: streams past ``MAX_STREAMS`` get a 503 and closing
  a stream frees its slot.
"""

from __future__ import annotations

import threading
import time

import pytest
import yaml

from config.config import TestConfig
from web import scheduler
from web.app import create_app
from web.routes import progress
from web.run_state import state


@pytest.fixture()
def app(tmp_path):
    """Create a Flask test-app with isolated data directories and a finished setup."""
    cfg = TestConfig()
    cfg.DATA_ROOT = tmp_path
    cfg.CONFIG_PATH = tmp_path / "backup_config.yml"
    cfg.DB_PATH = tmp_path / "log.db"
    cfg.SSH_KEY_DIR = tmp_path / "ssh"
    cfg.SSH_KEY_DIR.mkdir(parents=True, exist_ok=True)
    tasks = [{"name": f"t{i}", "source": "/data", "destination": "/backup"} for i in range(8)]
    cfg.CONFIG_PATH.write_text(yaml.dump({"tasks": tasks}), encoding="utf-8")
    application = create_app(cfg)
    yield application
    for job in scheduler.get_scheduler().get_jobs():
        if job.id.startswith("backup_task_"):
            job.remove()


@pytest.fixture()
def client(app, monkeypatch):
    """Test client with setup treated as complete and the Gmail check passing."""
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda *a, **k: True)
    monkeypatch.setattr("web.routes.schedule._check_gmail", lambda app: None)
    return app.test_client()


@pytest.fixture()
def slow_backup(monkeypatch):
    """Replace the backup body with one that blocks until released.

    Yields:
        tuple: (started, release, calls) — an Event set when a run begins,
        an Event the test sets to let runs finish, and the list of task names
        the runs were started with.
    """
    started = threading.Event()
    release = threading.Event()
    calls: list = []

    def fake(app, config_path, gmail_password, task_name=None, progress_file=None):
        calls.append(task_name)
        started.set()
        assert release.wait(5)

    monkeypatch.setattr(scheduler, "_run_with_live_output", fake)
    yield started, release, calls
    release.set()
    # Leave the slot free for the next test.
    deadline = time.monotonic() + 5
    while scheduler.is_run_active() and time.monotonic() < deadline:
        time.sleep(0.01)


def test_run_backup_starts_run_state(app, monkeypatch):
    """A run reaches the backup itself and leaves run_state finished."""
    monkeypatch.setattr(scheduler, "_run_with_live_output", lambda *a, **k: None)
    scheduler._run_backup(app, "t0")
    snap = state.snapshot()
    assert snap["task_name"] == "t0"
    assert snap["active"] is False
    assert snap["success"] is True
    assert not scheduler.is_run_active()


def test_concurrent_run_now_starts_one_backup(app, client, slow_backup):
    """Two "Run now" requests at once start exactly one backup."""
    started, release, calls = slow_backup
    barrier = threading.Barrier(2)

    def post():
        c = app.test_client()
        barrier.wait()
        c.post("/schedule/run-now")

    threads = [threading.Thread(target=post) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert started.wait(5)
    time.sleep(0.1)
    assert len(calls) == 1
    release.set()


def test_run_now_refused_during_scheduled_run(app, client, slow_backup):
    """"Run now" during a scheduled run does not start a second backup."""
    started, release, calls = slow_backup
    sched_thread = threading.Thread(target=scheduler._run_backup, args=(app, "t0"))
    sched_thread.start()
    assert started.wait(5)

    resp = client.post("/schedule/run-now")
    assert resp.status_code == 302
    assert client.get("/schedule/status").get_json()["running"] is True

    release.set()
    sched_thread.join(5)
    assert calls == ["t0"]
    assert client.get("/schedule/status").get_json()["running"] is False


def test_scheduled_run_waits_for_manual_run(app, client, slow_backup):
    """A scheduled run that fires during a manual run waits, then runs."""
    started, release, calls = slow_backup
    client.post("/schedule/run-now")
    assert started.wait(5)

    sched_thread = threading.Thread(target=scheduler._run_backup, args=(app, "t1"))
    sched_thread.start()
    time.sleep(0.1)
    assert calls == [None]  # still waiting for the slot

    release.set()
    sched_thread.join(5)
    assert calls == [None, "t1"]


def test_concurrent_save_schedule_keeps_every_change(app):
    """Saves for different tasks from many threads all land in the config."""
    names = [f"t{i}" for i in range(8)]
    barrier = threading.Barrier(len(names))

    def save(name):
        barrier.wait()
        scheduler.save_schedule(app, {"cron": "0 3 * * *", "enabled": True}, task_name=name)

    threads = [threading.Thread(target=save, args=(n,)) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    raw = yaml.safe_load(app.config["CONFIG_PATH"].read_text(encoding="utf-8"))
    assert all(t.get("schedule", {}).get("enabled") for t in raw["tasks"])
    jobs = {j.id for j in scheduler.get_scheduler().get_jobs()}
    assert {f"backup_task_{n}" for n in names} <= jobs


def test_stream_cap_returns_503_and_frees_slots(app, client):
    """Streams past the cap get 503; a closed stream frees its slot.

    Each stream is held open in its own thread, as gunicorn's gthread worker
    would serve it.
    """
    opened = threading.Barrier(progress.MAX_STREAMS + 1)
    done = threading.Event()
    statuses: list = []

    def hold_stream():
        resp = app.test_client().get("/progress/stream", buffered=False)
        statuses.append(resp.status_code)
        next(iter(resp.response))
        opened.wait(5)
        done.wait(5)
        resp.close()

    threads = [threading.Thread(target=hold_stream) for _ in range(progress.MAX_STREAMS)]
    for t in threads:
        t.start()
    try:
        opened.wait(5)
        assert statuses == [200] * progress.MAX_STREAMS
        over = client.get("/progress/stream")
        assert over.status_code == 503
        assert over.headers["Retry-After"]
    finally:
        done.set()
        for t in threads:
            t.join(5)

    again = client.get("/progress/stream")
    assert again.status_code == 200
