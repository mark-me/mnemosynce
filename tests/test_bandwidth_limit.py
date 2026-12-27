"""A bandwidth limit for the sync to the remote store (sync_bandwidth_limit).

- The value: rsync's units, 0 for no limit, refused when rsync would not take it
  or would read it as KiB without a unit; checked by ConfigFile and the editor.
- The task's limit goes before the one at the top, 0 in a task means none.
- main hands it to BackupTask, which passes it to the sync script, which gives
  every rsync to the remote store --bwlimit, and nothing else.
- The progress file holds the speed and the limit, for the progress view.
"""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml

from backup_server.backup_task import BackupTask
from backup_server.config_file import (
    ConfigFile,
    bandwidth_limit_bytes,
    bandwidth_limit_errors,
    sync_bandwidth_limit,
)
from backup_server.main import main
from web.run_state import read_sync_progress

SYNC = Path(__file__).parent.parent / "src" / "backup_server" / "sync_backup_to_remote.sh"
needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


# --- the value ---------------------------------------------------------------


@pytest.mark.parametrize("value, limit", [
    (0, 0), ("0", 0),
    ("500K", 500 * 1024), ("5M", 5 * 1024**2), ("5m", 5 * 1024**2), ("1.5M", int(1.5 * 1024**2)),
    ("2G", 2 * 1024**3), ("5MB", 5_000_000), ("5MiB", 5 * 1024**2), ("500kb", 500_000),
    (" 5M ", 5 * 1024**2), ("0.5K", 512),
])
def test_a_limit_rsync_takes(value, limit):
    assert bandwidth_limit_bytes(value) == limit


@pytest.mark.parametrize("value", [
    5000000, "5000000", "100",  # rsync would read these as KiB
    "0.4K", "0.1KB",            # below rsync's 512 bytes
    "5x", "5 M", "-5M", "5T", "", None, True, 5.5, ["5M"],
    "1" * 10 + "M", "1.0001M",  # more digits than any limit needs
])
def test_a_limit_rsync_would_not_take_or_misread(value):
    assert bandwidth_limit_bytes(value) is None


def _config(**extra) -> dict:
    return {"dir_backup_local": "/l", "dir_backup_remote": "/r", "email_sender": "a@x",
            "email_report": "a@x", "tasks": [{"name": "t", "dir_source": "/s"}], **extra}


def test_errors_name_the_top_and_the_task():
    config = _config(sync_bandwidth_limit="fast")
    config["tasks"].append({"name": "Photos", "dir_source": "/p", "sync_bandwidth_limit": 5000})
    errors = bandwidth_limit_errors(config)
    assert len(errors) == 2
    assert errors[0].startswith("sync_bandwidth_limit must be")
    assert errors[1].startswith("Task 'Photos': sync_bandwidth_limit must be")
    assert bandwidth_limit_errors(_config(sync_bandwidth_limit="5M")) == []
    assert bandwidth_limit_errors(_config()) == []


def test_reading_the_config_refuses_a_wrong_limit(tmp_path):
    path = tmp_path / "config.yml"
    path.write_text(yaml.dump(_config(sync_bandwidth_limit="5000000")))
    with pytest.raises(ValueError, match="sync_bandwidth_limit must be"):
        ConfigFile(str(path)).read()


def test_the_config_editor_refuses_a_wrong_limit(client):
    config = _config()
    config["tasks"][0]["sync_bandwidth_limit"] = "5x"
    resp = client.post("/config/", data={"raw_yaml": yaml.dump(config)})
    assert resp.status_code == 422
    assert "sync_bandwidth_limit must be" in resp.get_data(as_text=True)


@pytest.mark.parametrize("top, task, limit", [
    (None, None, None),
    ("5M", None, "5M"),
    ("5M", "2M", "2M"),
    ("5M", 0, None),      # 0 in a task: no limit for that task
    (None, "500K", "500K"),
    (0, None, None),
])
def test_the_task_limit_goes_first(top, task, limit):
    config = {} if top is None else {"sync_bandwidth_limit": top}
    task_config = {"name": "t"} if task is None else {"name": "t", "sync_bandwidth_limit": task}
    assert sync_bandwidth_limit(config, task_config) == limit


def test_a_long_value_is_refused_at_once():
    start = time.monotonic()
    assert bandwidth_limit_bytes("9" * 100_000) is None
    assert bandwidth_limit_bytes("9" * 100_000 + "M") is None
    assert time.monotonic() - start < 0.1


# --- main and BackupTask -----------------------------------------------------


def test_main_hands_each_task_its_limit(tmp_path, src_dir, dst_dir, monkeypatch):
    import backup_server.main as main_module

    from .test_main import _FakeBackupTask

    config = _config(dir_backup_local=str(dst_dir), sync_bandwidth_limit="5M")
    config["tasks"] = [
        {"name": "a", "dir_source": str(src_dir)},
        {"name": "b", "dir_source": str(src_dir), "sync_bandwidth_limit": "1M"},
        {"name": "c", "dir_source": str(src_dir), "sync_bandwidth_limit": 0},
    ]
    path = tmp_path / "config.yml"
    path.write_text(yaml.dump(config))
    limits = {}

    def _task(**kw):
        limits[kw["task"]["name"]] = kw["bandwidth_limit"]
        return _FakeBackupTask(kw["task"])

    class _Email:
        def __init__(self, **kw):
            pass

        def send_mail(self, lst_task_status, notices=None, checks=None, no_copy=None):
            pass

    monkeypatch.setattr(main_module, "BackupTask", _task)
    monkeypatch.setattr(main_module, "EmailReport", _Email)
    main(file_config=str(path), mail_settings={"GMAIL_PASSWORD": "pw"})
    assert limits == {"a": "5M", "b": "1M", "c": None}


def _envs_of_sync(work_dir, src_dir, dst_dir, **kwargs) -> dict:
    envs = []

    def runner(cmd, **kw):
        envs.append(kw.get("env") or {})
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    task = BackupTask(
        task={"name": "t", "dir_source": str(src_dir), "excludes": []},
        dir_local=str(dst_dir), dir_remote="/remote", work_dir=work_dir, runner=runner, **kwargs,
    )
    task._sync_remote()
    return envs[0]


def test_the_sync_script_gets_the_limit(work_dir, src_dir, dst_dir):
    env = _envs_of_sync(work_dir, src_dir, dst_dir, bandwidth_limit="5M")
    assert env["MNEMOSYNCE_SYNC_BWLIMIT"] == "5M"


def test_without_a_limit_the_script_gets_none(work_dir, src_dir, dst_dir, monkeypatch):
    monkeypatch.delenv("MNEMOSYNCE_SYNC_BWLIMIT", raising=False)
    env = _envs_of_sync(work_dir, src_dir, dst_dir, ssh_config_file=Path("/x"))
    assert "MNEMOSYNCE_SYNC_BWLIMIT" not in env


# --- the sync script ---------------------------------------------------------


@pytest.fixture
def sync_dirs(tmp_path):
    """A task with two snapshots: one file of 300 kB, then a second file."""
    task = tmp_path / "local" / "T"
    (task / "2026-01-01").mkdir(parents=True)
    (task / "2026-01-01" / "f").write_bytes(os.urandom(300_000))
    shutil.copytree(task / "2026-01-01", task / "2026-02-01", copy_function=os.link)
    (task / "2026-02-01" / "g").write_bytes(os.urandom(1000))
    (tmp_path / "remote").mkdir()
    return tmp_path


def _recording_rsync(tmp_path: Path) -> tuple[Path, Path]:
    """An rsync on PATH that writes each call's arguments on a line, then runs the real one."""
    bin_dir, calls = tmp_path / "bin", tmp_path / "calls"
    bin_dir.mkdir()
    (bin_dir / "rsync").write_text(
        f'#!/bin/sh\necho "$*" >> "{calls}"\nexec "{shutil.which("rsync")}" "$@"\n'
    )
    (bin_dir / "rsync").chmod(0o755)
    return bin_dir, calls


def _run_sync(tmp_path: Path, limit: str | None, progress: bool = False) -> None:
    bin_dir, _ = _recording_rsync(tmp_path)
    env = {**os.environ, "MNEMOSYNCE_SSH_CONFIG": str(tmp_path / "no-ssh-config"),
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    env.pop("MNEMOSYNCE_SYNC_BWLIMIT", None)
    env.pop("MNEMOSYNCE_PROGRESS_FILE", None)
    if limit:
        env["MNEMOSYNCE_SYNC_BWLIMIT"] = limit
    if progress:
        env.update(MNEMOSYNCE_PROGRESS_FILE=str(tmp_path / "progress"), MNEMOSYNCE_TASK="T")
    subprocess.run(
        ["bash", str(SYNC), "T", str(tmp_path / "local"), str(tmp_path / "remote")],
        env=env, check=True, capture_output=True,
    )


@needs_rsync
def test_every_rsync_to_the_remote_store_is_limited(sync_dirs):
    _run_sync(sync_dirs, "200K")
    calls = (sync_dirs / "calls").read_text().splitlines()
    sends = [c for c in calls if "--list-only" not in c]
    assert len(sends) == 3  # the task folder, then each snapshot
    assert all("--bwlimit=200K" in c for c in sends)
    assert (sync_dirs / "remote" / "T" / "2026-02-01" / "g").exists()


@needs_rsync
def test_without_a_limit_rsync_runs_at_full_speed(sync_dirs):
    _run_sync(sync_dirs, None)
    assert "--bwlimit" not in (sync_dirs / "calls").read_text()


@needs_rsync
def test_the_limit_slows_the_sync_and_the_progress_shows_it(sync_dirs):
    """300 kB at 100 KiB per second takes about three seconds."""
    start = time.monotonic()
    _run_sync(sync_dirs, "100K", progress=True)
    assert time.monotonic() - start >= 1.5
    progress = read_sync_progress(str(sync_dirs / "progress"), "T")
    assert progress["bwlimit"] == 100 * 1024
    assert progress["snapshots_done"] == 2


# --- the progress file -------------------------------------------------------


def test_the_progress_holds_the_speed_and_the_limit(tmp_path):
    f = tmp_path / "p"
    f.write_text("task=T\nsnapshots_total=1\nsnapshot=2026-01-01\nspeed=1092752\nbwlimit=1M\n")
    progress = read_sync_progress(str(f), "T")
    assert progress["speed"] == 1092752
    assert progress["bwlimit"] == 1024**2


def test_a_progress_without_a_limit_or_speed(tmp_path):
    f = tmp_path / "p"
    f.write_text("task=T\nsnapshots_total=1\nspeed=\nbwlimit=\n")
    progress = read_sync_progress(str(f), "T")
    assert progress["speed"] == 0
    assert progress["bwlimit"] is None
