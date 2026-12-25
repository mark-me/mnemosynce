"""A task's before_backup command: a database dump, say, before the backup copies.

Covers:

- Validation of before_backup and before_backup_timeout, in the engine and in
  the config editor.
- Where the command runs: in a local shell, or over SSH on the source's host.
- A command that fails or times out fails the backup step without copying,
  skips retention and sync, and leaves a log without the command in it.
- A real run: the file the command writes is in the snapshot.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from backup_server.backup_task import BackupTask
from backup_server.config_file import ConfigFile, before_backup_errors

SECRET_COMMAND = "PGPASSWORD=hunter2 pg_dump -Fc app > /srv/dumps/app.dump"


class Recorder:
    """A runner that records each command and answers with *results* in turn
    (default: success). A result may be an exception to raise."""

    def __init__(self, *results):
        self.calls: list[tuple[list, dict]] = []
        self._results = list(results)

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        result = self._results.pop(0) if self._results else (0, "", "")
        if isinstance(result, BaseException):
            raise result
        code, out, err = result
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr=err)


def _task(tmp_path, source, runner, **extra) -> BackupTask:
    return BackupTask(
        task={"name": "db", "dir_source": source, "excludes": [], **extra},
        dir_local=str(tmp_path / "local"),
        dir_remote="user@backup:/remote",
        work_dir=tmp_path,
        runner=runner,
        ssh_config_file=tmp_path / "ssh_config",
    )


# --- validation --------------------------------------------------------------


@pytest.mark.parametrize("extra, error", [
    ({}, None),
    ({"before_backup": "pg_dump app > /x"}, None),
    ({"before_backup": "x", "before_backup_timeout": 60}, None),
    ({"before_backup": ""}, "must be a command"),
    ({"before_backup": ["pg_dump"]}, "must be a command"),
    ({"before_backup": "x", "before_backup_timeout": 0}, "whole number of seconds"),
    ({"before_backup": "x", "before_backup_timeout": "60"}, "whole number of seconds"),
    ({"before_backup": "x", "before_backup_timeout": True}, "whole number of seconds"),
    ({"before_backup_timeout": 60}, "without before_backup"),
])
def test_before_backup_validation(extra, error):
    errors = before_backup_errors({"name": "db", "dir_source": "/x", **extra})
    if error is None:
        assert errors == []
    else:
        assert len(errors) == 1 and error in errors[0]


def test_engine_refuses_an_invalid_before_backup(tmp_path):
    config = tmp_path / "config.yml"
    config.write_text(yaml.dump({
        "dir_backup_local": "/l", "dir_backup_remote": "u@h:/r",
        "email_sender": "a@b.c", "email_report": "a@b.c",
        "tasks": [{"name": "db", "dir_source": "/x", "before_backup": ""}],
    }))
    read = ConfigFile(file_config=str(config))
    read.read()
    assert "before_backup" in read.refused_tasks["db"][0]


def test_config_editor_reports_an_invalid_before_backup():
    from web.routes.config_editor import _validate

    raw = yaml.dump({
        "dir_backup_local": "/l", "dir_backup_remote": "u@h:/r",
        "email_sender": "a@b.c", "email_report": "a@b.c",
        "tasks": [{"name": "db", "dir_source": "/x", "before_backup_timeout": -1}],
    })
    assert any("before_backup_timeout" in e for e in _validate(raw))


# --- where it runs -----------------------------------------------------------


def test_local_source_runs_the_command_in_a_shell_first(tmp_path):
    runner = Recorder()
    task = _task(tmp_path, str(tmp_path), runner, before_backup="make-dump")
    assert task._backup() is True
    (first, kwargs), (second, _) = runner.calls
    assert first == ["sh", "-c", "make-dump"]
    assert kwargs["timeout"] == 3600
    assert second[0].endswith("backup.sh")


def test_remote_source_runs_the_command_over_ssh(tmp_path):
    runner = Recorder()
    task = _task(tmp_path, "mark@dbhost:/srv/dumps/", runner,
                 before_backup="make-dump", before_backup_timeout=60)
    task._backup()
    cmd, kwargs = runner.calls[0]
    assert cmd == ["ssh", "-F", str(tmp_path / "ssh_config"), "-o", "BatchMode=yes",
                   "-o", "ConnectTimeout=10", "mark@dbhost", "make-dump"]
    assert kwargs["timeout"] == 60


def test_no_command_runs_only_the_backup(tmp_path):
    runner = Recorder()
    _task(tmp_path, str(tmp_path), runner)._backup()
    assert len(runner.calls) == 1
    assert runner.calls[0][0][0].endswith("backup.sh")


# --- failure -----------------------------------------------------------------


def _run_failing(tmp_path, result, caplog, **extra):
    caplog.set_level(logging.INFO, logger="backup_server")
    runner = Recorder(result)
    task = _task(tmp_path, str(tmp_path), runner, before_backup=SECRET_COMMAND, **extra)
    task._test_locations_local = lambda: True
    status = task.start()
    return runner, status


def test_failing_command_fails_the_backup_step_without_copying(tmp_path, caplog):
    runner, status = _run_failing(tmp_path, (1, "", "pg_dump: connection refused"), caplog)
    assert len(runner.calls) == 1  # backup.sh never ran
    assert status["success"] is False
    backup, retention, sync, space = status["steps"]
    assert space.get("skipped")
    assert backup["step"] == "backup" and backup["success"] is False
    assert not backup.get("skipped")
    assert retention.get("skipped") and sync.get("skipped")

    log = Path(backup["file_log"])
    assert log.name == "db_before_backup.log"
    text = log.read_text()
    assert "exit code 1" in text
    assert "connection refused" in text
    # The command may hold a password; it is in neither the step log nor the app log
    assert "hunter2" not in text
    assert "hunter2" not in caplog.text
    assert "connection refused" in caplog.text


def test_command_that_times_out_fails_the_backup_step(tmp_path, caplog):
    timeout = subprocess.TimeoutExpired(["sh"], 5, output=b"partial", stderr=b"still dumping")
    runner, status = _run_failing(tmp_path, timeout, caplog, before_backup_timeout=5)
    assert len(runner.calls) == 1
    text = Path(status["steps"][0]["file_log"]).read_text()
    assert "timed out after 5 s" in text
    assert "still dumping" in text


def test_command_that_cannot_start_fails_the_backup_step(tmp_path, caplog):
    runner, status = _run_failing(tmp_path, FileNotFoundError("sh"), caplog)
    assert status["steps"][0]["success"] is False
    assert "could not be started" in Path(status["steps"][0]["file_log"]).read_text()


def test_only_the_end_of_a_long_output_is_kept(tmp_path, caplog):
    dump = "x" * 5_000_000 + "END"
    _, status = _run_failing(tmp_path, (1, dump, ""), caplog)
    text = Path(status["steps"][0]["file_log"]).read_text()
    assert len(text) < 50_000
    assert text.endswith("END")


def test_progress_events_cover_the_command(tmp_path, caplog):
    """The command is part of the backup step: one start, one failed end."""
    _run_failing(tmp_path, (1, "", "boom"), caplog)
    events = [(r.progress["event"], r.progress.get("step")) for r in caplog.records
              if hasattr(r, "progress")]
    assert events[:2] == [("step_start", "backup"), ("step_end", "backup")]


# --- a real run --------------------------------------------------------------


@pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")
def test_the_dump_is_in_the_snapshot(tmp_path):
    source = tmp_path / "dumps"
    source.mkdir()
    name = f"db-{tmp_path.name}"  # backup.sh locks /tmp/<name>.lock
    task = BackupTask(
        task={"name": name, "dir_source": f"{source}/", "excludes": [],
              "before_backup": f"echo 'the dump' > '{source}/app.dump'"},
        dir_local=str(tmp_path / "local"),
        dir_remote="user@backup:/remote",
        work_dir=tmp_path,
    )
    assert task._backup() is True
    [snapshot] = [d for d in (tmp_path / "local" / name).iterdir() if d.is_dir()]
    assert (snapshot / "app.dump").read_text() == "the dump\n"
