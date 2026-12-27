"""Shared fixtures for the test suite: the backup engine, and the web app
(``app``, ``client`` and ``slow_backup``)."""
import functools
import inspect
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

from backup_server import config_file, dumps, mail_server, notify
from backup_server.backup_task import BackupTask
from backup_server.check import Check
from backup_server.database import LogDB
from backup_server.messages import recognized
from backup_server.restore import Restore
from backup_server.settings_trial import SettingsTrial
from backup_server.trial import Trial
from config.config import TestConfig
from tests.other_machine import OtherMachine
from web import runs, scheduler
from web.app import create_app

# Before the test files are loaded: a day worked out there is the day the tests run on
os.environ["TZ"] = "UTC"
time.tzset()


def set_time_zone(monkeypatch, name: str) -> None:
    """Run the rest of a test in time zone *name*: the app's and the C library's."""
    from web.clock import server_zone

    monkeypatch.setenv("TZ", name)
    time.tzset()
    server_zone.cache_clear()


@pytest.fixture(autouse=True)
def _messages_can_be_translated(monkeypatch):
    """Every message the engine writes down in any test is one that ``backup_server.messages``
    knows, so it can be shown and sent in another language."""
    unknown = []

    def watch(owner, name, message_of):
        original = getattr(owner, name)

        def watched(self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            message = message_of(result)
            if message and not recognized(message):
                unknown.append(message)
            return result

        monkeypatch.setattr(owner, name, watched)

    for owner in (Check, Restore):
        watch(owner, "run", lambda status: status["message"])
        watch(owner, "refuse", lambda status: status["message"])
    watch(Trial, "run", lambda status: next(
        (message for message in [*(one["message"] for one in status["databases"]),
                                 status["message"]] if not recognized(message)), None))
    watch(SettingsTrial, "run", lambda status: status["message"])
    for name in ("start", "refuse"):
        watch(BackupTask, name, lambda status: next(
            (s["skip_reason"] for s in status["steps"]
             if s.get("skip_reason") and not recognized(s["skip_reason"])), None))
    yield
    unknown += [p for p in _SETTING_PROBLEMS if not recognized(p)]
    _SETTING_PROBLEMS.clear()
    assert unknown == [], "add the text to backup_server/messages.py"


# What the engine found wrong with a setting in the current test
_SETTING_PROBLEMS: list[str] = []


@pytest.fixture(scope="session", autouse=True)
def _watch_the_checks_of_the_settings():
    """Keep every problem the engine finds with a setting, for the fixture above. Modules
    import these checks by name, so each name that is one of them is replaced."""
    def watched(check, problems_of):
        @functools.wraps(check)
        def run(*args, **kwargs):
            result = check(*args, **kwargs)
            _SETTING_PROBLEMS.extend(problems_of(result))
            return result
        return run

    def one(problem):
        return [problem] if problem else []

    checks = {check: watched(check, list) for check in (
        *(value for name, value in vars(config_file).items() if name.endswith("_errors")),
        dumps.dump_errors)}
    checks |= {check: watched(check, lambda result: one(result[1]))
               for check in (mail_server.find_mail_server, notify.find_notifier)}
    with pytest.MonkeyPatch.context() as patch:
        for module in [m for m in sys.modules.values()
                       if getattr(m, "__name__", "").startswith(("backup_server", "web", "test_"))]:
            for name, value in list(vars(module).items()):
                if inspect.isfunction(value) and value in checks:
                    patch.setattr(module, name, checks[value])
        patch.setattr(notify.Notifier, "send", watched(notify.Notifier.send, one))
        yield


@pytest.fixture(autouse=True)
def _utc(monkeypatch):
    """Every test runs in UTC, whatever the time zone of the machine; a test
    that is about time zones sets its own with ``set_time_zone``."""
    from web.clock import server_zone

    set_time_zone(monkeypatch, "UTC")
    yield
    monkeypatch.undo()
    time.tzset()
    server_zone.cache_clear()


@pytest.fixture(autouse=True)
def _fresh_login_limit():
    """Failed logins in one test never block a login in another."""
    from web.login_limit import limiter

    limiter.reset()
    yield
    limiter.reset()


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

@pytest.fixture
def db() -> LogDB:
    """In-memory SQLite database — fast, isolated, no file cleanup needed."""
    with LogDB(":memory:") as database:
        yield database


# ---------------------------------------------------------------------------
# Subprocess faking
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_runner():
    """Factory that returns a subprocess.run-compatible callable."""
    def make(returncode: int = 0, stderr: str = "", stdout: str = "") -> callable:
        def runner(cmd, **kwargs):
            return subprocess.CompletedProcess(
                args=cmd, returncode=returncode, stdout=stdout, stderr=stderr
            )
        return runner
    return make


@pytest.fixture
def fake_runner_sequence():
    """Factory for a runner that returns different results on successive calls."""
    def make(results: list[tuple[int, str]]) -> callable:
        calls = iter(results)
        def runner(cmd, **kwargs):
            returncode, stderr = next(calls)
            return subprocess.CompletedProcess(
                args=cmd, returncode=returncode, stdout="", stderr=stderr
            )
        return runner
    return make


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """The machine ``me@pc``, which the app reaches with ping and ssh (``other_machine``)."""
    machine = OtherMachine(tmp_path / "other-machine")
    monkeypatch.setenv("PATH", f"{machine.bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("SSHPASS", raising=False)
    return machine


# ---------------------------------------------------------------------------
# Filesystem helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    """A tmp_path pre-populated with dummy shell scripts."""
    for name in ("backup.sh", "delete_old_backups.sh", "sync_backup_to_remote.sh"):
        (tmp_path / name).write_text("#!/bin/sh\n")
    return tmp_path


@pytest.fixture
def src_dir(tmp_path: Path) -> Path:
    """A source directory that actually exists on disk."""
    d = tmp_path / "source"
    d.mkdir()
    return d


@pytest.fixture
def dst_dir(tmp_path: Path) -> Path:
    """A local backup destination directory that actually exists on disk."""
    d = tmp_path / "destination"
    d.mkdir()
    return d


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def minimal_config(tmp_path: Path, src_dir: Path, dst_dir: Path) -> Path:
    """Write a minimal valid YAML config file and return its path."""
    config = {
        "dir_backup_local": str(dst_dir),
        "dir_backup_remote": "user@host:/remote",
        "email_sender": "sender@example.com",
        "email_report": "report@example.com",
        "email_admin": "",
        "tasks": [
            {
                "name": "test-task",
                "dir_source": str(src_dir),
                "excludes": ["tmp", ".cache"],
            }
        ],
    }
    config_file = tmp_path / "config.yml"
    config_file.write_text(yaml.dump(config), encoding="utf-8")
    return config_file


# ---------------------------------------------------------------------------
# Web app
# ---------------------------------------------------------------------------

@pytest.fixture()
def app(tmp_path):
    """Create a Flask test-app with isolated data directories and a finished setup."""
    cfg = TestConfig()
    cfg.DATA_ROOT = tmp_path
    cfg.CONFIG_PATH = tmp_path / "backup_config.yml"
    cfg.DB_PATH = tmp_path / "log.db"
    cfg.SSH_KEY_DIR = tmp_path / "ssh"
    cfg.HELP_DIR = tmp_path / "help"  # not built: the help links go to the published docs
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
    """Test client with setup treated as complete and the mail check passing."""
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda *a, **k: True)
    monkeypatch.setattr("web.routes.schedule._check_mail", lambda app: None)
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

    def fake(app, config_path, gmail_password, task_name=None, progress_file=None,
             stop=None):
        calls.append(task_name)
        started.set()
        assert release.wait(5)

    monkeypatch.setattr(runs, "_run_with_live_output", fake)
    yield started, release, calls
    release.set()
    # Leave the slot free for the next test.
    deadline = time.monotonic() + 5
    while runs.is_run_active() and time.monotonic() < deadline:
        time.sleep(0.01)
