"""A run is written down when it starts, so one that is interrupted is not lost.

Covers the open run as BackupTask reports it, storing interrupted runs (and
leaving a run that another process still holds), the database migration, the
next report mentioning them once, and how the history shows them.
"""

import fcntl
import sqlite3
import time

import yaml

from backup_server import main as main_module
from backup_server.backup_task import BackupTask
from backup_server.database import INTERRUPTED_STEP, NOT_REACHED_STEP, LogDB
from backup_server.email_report import EmailReport
from backup_server.task_lock import task_lock_held
from tests.email_samples import parts


def _status(name="t0", start=1000.0, steps=(), step=None, lock_path=None):
    return {"name": name, "dt_task_start": start, "steps": list(steps), "step": step,
            "lock_path": lock_path}


def _rows(db, task="t0"):
    return db.db.execute(
        "SELECT id_step, success_step, success_task, skip_reason, interrupted, dt_task_end "
        "FROM task_run WHERE id_task = ? ORDER BY rowid", (task,)
    ).fetchall()


# --- the open run -------------------------------------------------------------


def test_backup_task_reports_the_run_as_it_goes(tmp_path, src_dir, dst_dir, fake_runner):
    """on_change sees the run start, each step start and end, with the lock file."""
    seen = []
    task = BackupTask(
        task={"name": "t0", "dir_source": str(src_dir), "excludes": []},
        dir_local=str(dst_dir), dir_remote=str(tmp_path / "remote"), work_dir=tmp_path,
        runner=fake_runner(),
        on_change=lambda s: seen.append(
            ((s["step"] or {}).get("step"), [step["step"] for step in s["steps"]])
        ),
    )
    (tmp_path / "remote").mkdir()
    (dst_dir / "t0").mkdir()
    status = task.start()

    assert status["success"]
    assert seen == [
        (None, []),
        ("backup", []), (None, ["backup"]),
        ("retention", ["backup"]), (None, ["backup", "retention"]),
        ("sync", ["backup", "retention"]), (None, ["backup", "retention", "sync"]),
        ("space", ["backup", "retention", "sync"]),
        (None, ["backup", "retention", "sync", "space"]),
    ]
    assert status["lock_path"].endswith(".lock")


def test_a_failure_to_write_the_run_down_does_not_stop_the_backup(
    tmp_path, src_dir, dst_dir, fake_runner
):
    def broken(_status):
        raise sqlite3.OperationalError("database is locked")

    task = BackupTask(
        task={"name": "t0", "dir_source": str(src_dir), "excludes": []},
        dir_local=str(dst_dir), dir_remote=str(dst_dir), work_dir=tmp_path,
        runner=fake_runner(), on_change=broken,
    )
    assert task.start()["success"]


def test_a_stored_run_is_no_longer_open(db):
    db.open_run(_status(step={"step": "backup", "dt_start": 1001.0}))
    status = _status(steps=[{"step": "backup", "success": True, "dt_start": 1001.0,
                             "dt_end": 1002.0}])
    status.update(success=True, dt_task_end=1003.0)

    db.add_task_run(status)

    assert db.close_interrupted_runs(lambda _: False) == []
    assert [r[4] for r in _rows(db)] == [0]


# --- storing interrupted runs ----------------------------------------------------


def test_an_open_run_nobody_holds_is_stored_as_interrupted(db):
    done = {"step": "backup", "success": True, "dt_start": 1001.0, "dt_end": 1050.0,
            "time_elapsed": "00:00:49", "dir_from": "/src/", "dir_to": "/dst/"}
    db.open_run(_status(steps=[done], step={"step": "retention", "dt_start": 1051.0}))

    assert db.close_interrupted_runs(lambda _: False) == ["t0"]

    assert _rows(db) == [
        ("backup", 1, 0, None, 1, None),
        ("retention", 0, 0, INTERRUPTED_STEP, 1, None),
        ("sync", 0, 0, NOT_REACHED_STEP, 1, None),
    ]
    assert db.db.execute("SELECT COUNT(*) FROM run_open").fetchone() == (0,)
    [notice] = db.unreported_notices()
    assert (notice["kind"], notice["task"], notice["dt"], notice["detail"]) == (
        "interrupted", "t0", 1000.0, "retention")


def test_a_run_interrupted_between_steps_is_on_the_next_step(db):
    """Interrupted while checking the remote, after retention: the sync step."""
    steps = [{"step": s, "success": True, "dt_start": 1001.0} for s in ("backup", "retention")]
    db.open_run(_status(steps=steps))
    db.close_interrupted_runs(lambda _: False)
    assert [(r[0], r[3]) for r in _rows(db)][-1] == ("sync", INTERRUPTED_STEP)


def test_a_run_another_process_still_holds_is_left_alone(db, tmp_path):
    """A run from the command line, going while the web app starts."""
    lock = tmp_path / "task.lock"
    db.open_run(_status(lock_path=str(lock)))
    with open(lock, "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert task_lock_held(str(lock))
        assert db.close_interrupted_runs(task_lock_held) == []
    assert not task_lock_held(str(lock))
    assert db.close_interrupted_runs(task_lock_held) == ["t0"]


def test_a_lock_file_that_is_gone_is_not_held(tmp_path):
    assert not task_lock_held(str(tmp_path / "gone.lock"))
    assert not task_lock_held(None)


def test_an_older_database_gets_the_new_column(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE task_run (id_task TEXT, dt_task_start REAL, dt_task_end REAL, "
        "success_task INTEGER, id_step TEXT, dt_step_start REAL, dt_step_end REAL, "
        "success_step INTEGER, dir_from TEXT, dir_to TEXT, time_elapsed TEXT)"
    )
    conn.execute("INSERT INTO task_run VALUES ('t0', 1, 2, 1, 'backup', 1, 2, 1, '', '', '')")
    conn.commit()
    conn.close()

    with LogDB(str(path)) as db:
        assert _rows(db) == [("backup", 1, 1, None, None, 2)]
        db.open_run(_status(start=5.0))
        assert db.close_interrupted_runs(lambda _: False) == ["t0"]


# --- main() and the report ----------------------------------------------------


class _Email:
    sent: list = []
    works = True

    def __init__(self, **kw):
        pass

    def send_mail(self, lst_task_status, notices=None, checks=None, no_copy=None,
                  trials=None):
        _Email.sent.append([n["task"] for n in notices or []])
        return _Email.works


def _run_main(tmp_path, monkeypatch, task_start):
    config = tmp_path / "config.yml"
    config.write_text(yaml.dump({
        "dir_backup_local": str(tmp_path / "dst"), "dir_backup_remote": str(tmp_path / "r"),
        "email_sender": "a@example.com", "email_report": "a@example.com", "email_admin": "",
        "tasks": [{"name": "t0", "dir_source": str(tmp_path)}],
    }))

    class _Task:
        def __init__(self, **kw):
            self._on_change = kw["on_change"]

        def start(self):
            return task_start(self._on_change)

    monkeypatch.setattr(main_module, "BackupTask", _Task)
    monkeypatch.setattr(main_module, "EmailReport", _Email)
    monkeypatch.setattr(main_module, "get_config", lambda: type("C", (), {
        "DB_PATH": tmp_path / "log.db", "SSH_CONFIG_PATH": None})())
    monkeypatch.chdir(tmp_path)
    main_module.main(file_config=str(config), mail_settings={"GMAIL_PASSWORD": "pw"})


def _ok(on_change):
    now = time.time()
    status = {"name": "t0", "dt_task_start": now, "dt_task_end": now, "success": True,
              "steps": [{"step": "backup", "success": True, "dt_start": now, "dt_end": now}]}
    on_change({**status, "step": None})
    return status


def test_the_next_run_stores_an_interrupted_run_and_reports_it_once(tmp_path, monkeypatch):
    _Email.sent, _Email.works = [], True
    with LogDB(str(tmp_path / "log.db")) as db:
        db.open_run(_status(start=10.0))

    _run_main(tmp_path, monkeypatch, _ok)
    _run_main(tmp_path, monkeypatch, _ok)

    assert _Email.sent == [["t0"], []]
    with LogDB(str(tmp_path / "log.db")) as db:
        assert [r[4] for r in _rows(db)].count(1) == 3  # the interrupted run's steps


def test_a_report_that_was_not_sent_leaves_the_notice_for_the_next(tmp_path, monkeypatch):
    _Email.sent, _Email.works = [], False
    with LogDB(str(tmp_path / "log.db")) as db:
        db.open_run(_status(start=10.0))
    _run_main(tmp_path, monkeypatch, _ok)
    _Email.works = True
    _run_main(tmp_path, monkeypatch, _ok)
    assert _Email.sent == [["t0"], ["t0"]]


def test_a_run_whose_program_ends_is_stored_as_interrupted_at_once(tmp_path, monkeypatch):
    _Email.sent, _Email.works = [], True

    def crash(on_change):
        on_change({"name": "t0", "dt_task_start": 20.0, "steps": [],
                   "step": {"step": "backup", "dt_start": 21.0}})
        raise SystemExit

    try:
        _run_main(tmp_path, monkeypatch, crash)
    except SystemExit:
        pass
    with LogDB(str(tmp_path / "log.db")) as db:
        assert _rows(db)[0][:4] == ("backup", 0, 0, INTERRUPTED_STEP)


def test_the_report_has_a_section_for_earlier_runs(db, tmp_path):
    log = tmp_path / "log.json"
    log.write_text("{}")
    report = EmailReport("a@example.com", "a@example.com", db_log=db, app_log=log,
                         send=lambda *a: None)
    now = time.time()
    status = {"name": "t1", "dt_task_start": now, "dt_task_end": now, "success": True,
              "steps": []}
    notices = [
        {"id": 1, "kind": "interrupted", "task": "t0", "dt": now, "detail": "sync"},
        {"id": 2, "kind": "missed", "task": "t2", "dt": now, "detail": "down"},
    ]
    message = report._compose_mail([status], notices)

    assert message["Subject"] == "Back-up succeeded · 2 earlier runs did not complete"
    for text in parts(message):
        assert "was interrupted during the sync step" in text
        assert "did not run: Mnemosynce was not running" in text


def test_the_report_without_earlier_runs_is_as_before(db, tmp_path):
    report = EmailReport("a@example.com", "a@example.com", db_log=db,
                         app_log=tmp_path / "none.json", send=lambda *a: None)
    now = time.time()
    status = {"name": "t1", "dt_task_start": now, "dt_task_end": now, "success": True,
              "steps": []}
    message = report._compose_mail([status])
    assert message["Subject"] == "Back-up succeeded"
    plain, html = parts(message)
    assert "did not complete" not in plain + html


# --- the history ----------------------------------------------------------------


def test_the_history_shows_an_interrupted_run(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.open_run(_status(name="t0", start=time.time(),
                            step={"step": "backup", "dt_start": time.time()}))
        db.close_interrupted_runs(lambda _: False)

    dashboard = client.get("/dashboard/").get_data(as_text=True)
    history = client.get("/activity/?task=t0").get_data(as_text=True)

    assert "Interrupted" in dashboard
    assert 'backup<span class="visually-hidden">: interrupted</span>' in dashboard
    assert '<span class="badge bg-warning text-dark">Interrupted</span>' in history
    assert INTERRUPTED_STEP in history
