"""Why a step failed: in the history, in the report by email and in the log attached to it."""
import email
import io
import os
import shutil
import sqlite3
import subprocess
import zipfile
from datetime import date, timedelta

import pytest

from backup_server import backup_task
from backup_server.backup_task import BackupTask
from backup_server.database import LogDB
from backup_server.email_report import EmailReport
from backup_server.shell import what_went_wrong
from tests.helpers import make_step, make_task_status
from web.dashboard_data import get_task_history

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")
not_root = pytest.mark.skipif(os.geteuid() == 0, reason="root may read and write everything")


@pytest.fixture
def run(tmp_path):
    """Run a whole task for real, as ``main`` does: the task's folder is the work folder."""
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "a.txt").write_text("a")

    def start(name, **task) -> dict:
        work = tmp_path / "local" / name
        work.mkdir(parents=True, exist_ok=True)
        return BackupTask(
            task={"name": name, "dir_source": str(tmp_path / "source"), **task},
            dir_local=str(tmp_path / "local"), dir_remote=str(tmp_path / "remote"), work_dir=work,
        ).start()
    return start


def _step(status, name) -> dict:
    return next(s for s in status["steps"] if s["step"] == name)


@needs_rsync
@not_root
def test_a_file_that_cannot_be_read(run, tmp_path):
    secret = tmp_path / "source" / "secret"
    secret.write_text("s")
    secret.chmod(0)
    step = _step(run("why-unreadable"), "backup")
    assert step["success"] is False
    assert step["skip_reason"].startswith("The step failed: rsync: ")
    assert "secret" in step["skip_reason"] and "Permission denied" in step["skip_reason"]
    # The log that is attached, and the one that stays in the task's folder
    assert "secret" in step["file_log"].read_text()
    history = tmp_path / "local" / "why-unreadable" / "backup.log"
    assert "secret" in history.read_text()
    secret.chmod(0o600)
    assert run("why-unreadable")["success"] is True
    text = history.read_text()
    assert text.count("===== Backup") == 2 and "Backup completed successfully" in text


@needs_rsync
@not_root
def test_the_retention_cannot_remove_a_snapshot(run, tmp_path):
    name = "why-retention"
    task_dir = tmp_path / "local" / name
    days = [(date.today() - timedelta(days=n)).isoformat() for n in range(40, 50)]
    for day in days:
        (task_dir / day).mkdir(parents=True)
    os_remove = tmp_path / "bin"
    os_remove.mkdir()
    (os_remove / "mv").write_text("#!/bin/sh\necho 'mv: cannot move it: Read-only file system' >&2"
                                  "\nexit 1\n")
    (os_remove / "mv").chmod(0o755)
    task = BackupTask(task={"name": name, "dir_source": str(tmp_path / "source")},
                      dir_local=str(tmp_path / "local"), dir_remote="", work_dir=task_dir)
    task._script_env = lambda: {**os.environ, "PATH": f"{os_remove}:{os.environ['PATH']}"}
    assert task._apply_retention_policy() is False
    step = task._status["steps"][0]
    assert step["skip_reason"] == "The step failed: mv: cannot move it: Read-only file system"
    assert "Removing " in step["file_log"].read_text()
    assert (task_dir / "remove_old.log").read_text() == step["file_log"].read_text()


def test_a_command_before_the_backup(run):
    step = _step(run("why-before", before_backup="echo one >&2; echo 'no such db' >&2; exit 3"),
                 "backup")
    assert step["skip_reason"] == "The before_backup command on this machine failed: no such db"
    step = _step(run("why-before", before_backup="exit 3"), "backup")
    assert step["skip_reason"] == "The before_backup command on this machine failed: exit code 3"
    step = _step(run("why-before", before_backup="echo busy >&2; sleep 5",
                     before_backup_timeout=1), "backup")
    assert step["skip_reason"].endswith("failed: timed out after 1 s")


def test_a_script_that_cannot_be_started(run, monkeypatch, tmp_path):
    monkeypatch.setattr(backup_task, "_SCRIPTS_DIR", tmp_path / "gone")
    reason = _step(run("why-script"), "backup")["skip_reason"]
    assert reason.startswith("The step failed: ") and "No such file" in reason


def test_a_backup_with_only_ignorable_words_is_no_success(tmp_path):
    """rsync's "Permission denied (13)" once made a success of a backup without a snapshot."""
    def runner(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, "", "rsync: x: Permission denied (13)")
    task = BackupTask({"name": "t", "dir_source": str(tmp_path)}, str(tmp_path), "",
                      work_dir=tmp_path, runner=runner)
    assert task._backup() is False


@pytest.mark.parametrize("stderr, said", [
    ("banner\nrsync: [sender] send_files failed to open \"/a\": Permission denied (13)\n"
     "rsync: [sender] send_files failed to open \"/b\": Permission denied (13)\n"
     "rsync error: some files/attrs were not transferred (code 23) at main.c(1338)\n",
     'rsync: [sender] send_files failed to open "/a": Permission denied (13)'),
    ("ssh: connect to host nas port 22: Connection timed out\n"
     "rsync: connection unexpectedly closed (0 bytes received so far) [Receiver]\n"
     "rsync error: unexplained error (code 255) at io.c(232)\n",
     "ssh: connect to host nas port 22: Connection timed out"),
    ("me@nas: Permission denied (publickey).\n"
     "rsync: connection unexpectedly closed (0 bytes received so far) [Receiver]\n"
     "rsync error: unexplained error (code 255) at io.c(232)\n",
     "me@nas: Permission denied (publickey)."),
    ("rsync error: received SIGINT (code 20)\n", "rsync error: received SIGINT (code 20)"),
    ("", "exit code 12"),
    ("x" * 9000, "x" * 500),
])
def test_the_line_that_says_most(stderr, said):
    assert what_went_wrong(subprocess.CompletedProcess([], 12, "", stderr)) == said


# --- where it is shown ------------------------------------------------------------


def test_the_history_tells_failed_from_skipped(tmp_path):
    failed = {**make_step("backup", False), "skip_reason": "The step failed: disk <full>"}
    failed["dt_end"] = failed["dt_start"] + 5
    skipped = {**make_step("sync", False), "skip_reason": "Previous step failed"}
    skipped["dt_end"] = skipped["dt_start"]
    status = make_task_status("docs", success=False)
    status["steps"] = [failed, skipped]
    path = tmp_path / "log.db"
    with LogDB(str(path)) as db:
        db.add_task_run(status)
    steps = {s["step"]: s["skipped"] for s in get_task_history(path)[0]["steps"]}
    assert steps == {"backup": False, "sync": True}


def test_the_report_says_why_and_has_the_log(db, tmp_path):
    log = tmp_path / "docs_backup.log"
    log.write_text("all of it")
    status = make_task_status("docs", success=False)
    status["steps"] = [
        {**make_step("backup", False), "skip_reason": "The step failed: disk <full>",
         "file_log": log},
        {**make_step("retention", False), "skip_reason": "Previous step failed"}]
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    sent = []
    EmailReport("a@example.com", "b@example.com", db, lambda *args: sent.append(args[2]),
                app_log=app_log).send_mail([status])
    parts = {p.get_filename() or p.get_content_subtype(): p.get_payload(decode=True)
             for p in email.message_from_string(sent[0]).walk() if not p.is_multipart()}
    assert "docs, backup: The step failed: disk <full>" in parts["plain"].decode()
    assert "disk &lt;full&gt;" in parts["html"].decode()
    assert "Previous step failed" not in parts["plain"].decode()
    with zipfile.ZipFile(io.BytesIO(parts["docs_backup.zip"])) as archive:
        assert archive.read("docs_backup.log") == b"all of it"


@needs_rsync
def test_a_report_of_a_run_that_succeeded_has_no_reasons(run, db, tmp_path):
    (tmp_path / "log.json").write_text("{}")
    report = EmailReport("a@example.com", "b@example.com", db, lambda *args: None,
                         app_log=tmp_path / "log.json")
    message = report._compose_mail([run("why-success")]).as_string()
    assert "What went wrong" not in message


@needs_rsync
def test_a_run_from_before_has_its_reasons_still(tmp_path):
    """Rows of an earlier version: a skipped step ended when it started."""
    path = tmp_path / "log.db"
    with LogDB(str(path)) as db:
        status = make_task_status("docs", success=False)
        status["steps"] = [{**make_step("backup", False), "skip_reason": "Previous step failed"}]
        db.add_task_run(status)
    with sqlite3.connect(path) as raw:
        raw.execute("UPDATE task_run SET dt_step_end = NULL")
    assert get_task_history(path)[0]["steps"][0]["skipped"] is True
