"""An error that nothing expected ends the task it is in, and not the run: the tasks after it
are backed up, and somebody is told."""
import logging
import shutil
import sqlite3

import pytest
import yaml

from backup_server import main as engine
from backup_server.backup_task import BackupTask
from backup_server.stop import StopSignal
from config.config import TestConfig

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run two tasks as the server does, the first with extra settings; returns the reason of
    each step that failed, per task, and what was told."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.txt").write_text("a")
    cfg = TestConfig()
    cfg.DATA_ROOT, cfg.DB_PATH = tmp_path, tmp_path / "log.db"
    cfg.SSH_CONFIG_PATH = tmp_path / "ssh_config"
    monkeypatch.setattr(engine, "get_config", lambda: cfg)
    monkeypatch.chdir(tmp_path)
    told = []
    monkeypatch.setattr(engine, "notify", lambda _settings, note: told.append(note) or True)

    def start(email=False, **first) -> tuple[dict, list]:
        source = {"dir_source": str(tmp_path / "docs")}
        config = {"dir_backup_local": str(tmp_path / "local"),
                  "dir_backup_remote": str(tmp_path / "remote"),
                  "tasks": [{"name": "unexpected-one", **source, **first},
                            {"name": "unexpected-two", **source}]}
        if email:
            config |= {"email_sender": "a@example.com", "email_report": "b@example.com",
                       "email_admin": ""}
        path = tmp_path / "backup_config.yml"
        path.write_text(yaml.dump(config))
        engine.main(str(path), mail_settings={"GMAIL_PASSWORD": "pw"}, stop=StopSignal())
        with sqlite3.connect(cfg.DB_PATH) as db:
            rows = db.execute("SELECT id_task, id_step, success_step, skip_reason, success_task "
                              "FROM task_run").fetchall()
            assert db.execute("SELECT COUNT(*) FROM run_open").fetchone() == (0,)
        assert len(rows) == 8, "every step of both tasks is stored"
        assert all(success for task, _, _, _, success in rows if task == "unexpected-two")
        return {step: reason for task, step, ok, reason, _ in rows
                if task == "unexpected-one" and not ok}, told
    return start


SKIPPED = {"retention": "Previous step failed", "sync": "Previous step failed",
           "space": "Previous step failed"}


@needs_rsync
def test_an_error_before_the_task_starts(run, monkeypatch):
    original = BackupTask._write_excludes

    def crash(self, excludes):
        if self._name == "unexpected-one":
            raise TypeError("a bug")
        original(self, excludes)

    monkeypatch.setattr(BackupTask, "_write_excludes", crash)
    failed, told = run()
    assert failed.pop("backup") == "The task stopped on an unexpected error: TypeError: a bug"
    assert failed == SKIPPED
    assert told[0].title == "Backup failed: unexpected-one"
    assert told[0].lines == ("unexpected-one: the backup step failed",)


@needs_rsync
def test_output_that_is_not_utf8_is_no_error(run):
    assert run(before_backup=r"printf 'caf\351\n'; printf 'caf\351\n' >&2") == ({}, [])


@needs_rsync
def test_the_reason_of_a_command_that_says_it_in_latin1(run):
    failed, _told = run(before_backup=r"printf 'caf\351\n' >&2; exit 1")
    assert failed["backup"] == "The before_backup command on this machine failed: caf\ufffd"


class _Events(logging.Handler):
    """Keeps the progress events, as the handler of the web app gets them."""

    def __init__(self):
        super().__init__()
        self.events = []

    def emit(self, record):
        if hasattr(record, "progress"):
            self.events.append(record.progress)


@needs_rsync
@pytest.mark.parametrize("method, step", [
    ("_test_locations_local", "backup"), ("_backup", "backup"), ("_run_before_backup", "backup"),
    ("_apply_retention_policy", "retention"), ("_sync_remote", "sync"),
])
def test_an_error_at_each_point_of_a_run(run, monkeypatch, method, step):
    view = _Events()
    monkeypatch.setattr(logging.getLogger("backup_server"), "level", logging.INFO)
    logging.getLogger("backup_server").addHandler(view)
    original = getattr(BackupTask, method)

    def crash(self):
        if self._name == "unexpected-one":
            raise RuntimeError("a bug")
        return original(self)

    monkeypatch.setattr(BackupTask, method, crash)
    try:
        failed, told = run(before_backup="true")
    finally:
        logging.getLogger("backup_server").removeHandler(view)
    steps = ["backup", "retention", "sync", "space"]
    assert list(failed) == steps[steps.index(step):], "those before it keep their result"
    assert failed[step] == "The task stopped on an unexpected error: RuntimeError: a bug"
    assert told[0].lines == (f"unexpected-one: the {step} step failed",)
    # The progress view hears how each step ended, so none stays running
    ended = {e["step"]: e["event"] for e in view.events if e["task"] == "unexpected-one"
             and e["event"] in ("step_end", "step_skipped")}
    assert list(ended) == steps
    assert ended[step] == "step_end"


@needs_rsync
def test_an_error_in_counting_the_space_leaves_the_result(run, monkeypatch):
    original = BackupTask._count_space

    def crash(self):
        if self._name == "unexpected-one":
            raise RuntimeError("a bug")
        original(self)

    monkeypatch.setattr(BackupTask, "_count_space", crash)
    failed, told = run()
    assert list(failed) == ["space"] and "a bug" in failed["space"]
    assert told == [], "the backup itself is fine"


@needs_rsync
def test_a_report_that_cannot_be_made_does_not_hold_back_the_notification(run, monkeypatch):
    class Broken:
        def __init__(self, **_kwargs):
            pass

        def send_mail(self, **_kwargs):
            raise OSError("No space left on device")

    monkeypatch.setattr(engine, "EmailReport", Broken)
    _failed, told = run(email=True, excludes=[2024])
    assert "unexpected-one" in told[0].title
    assert any("email" in line.lower() for line in told[0].lines)
