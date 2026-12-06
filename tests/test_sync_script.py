"""sync_backup_to_remote.sh copies snapshots one at a time, linked to the one before."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SYNC = Path(__file__).parent.parent / "src" / "backup_server" / "sync_backup_to_remote.sh"

pytestmark = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")

TASK = "Task"


@pytest.fixture
def dirs(tmp_path):
    """A local task folder with three hard-linked snapshots, as backup.sh makes them."""
    local, remote = tmp_path / "local", tmp_path / "remote"
    task = local / TASK
    first = task / "2026-01-01"
    (first / "sub").mkdir(parents=True)
    (first / "a").write_text("a")
    (first / "sub" / "b").write_text("b")
    (task / "backup.log").write_text("log")
    shutil.copytree(first, task / "2026-02-01", copy_function=os.link)
    (task / "2026-02-01" / "c").write_text("c")
    shutil.copytree(task / "2026-02-01", task / "2026-03-01", copy_function=os.link)
    (task / "2026-03-01" / "a").unlink()
    (task / "2026-03-01" / "a").write_text("changed")
    remote.mkdir()
    return tmp_path, task, remote


def run_sync(tmp_path: Path, path_prefix: str | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "MNEMOSYNCE_SSH_CONFIG": str(tmp_path / "no-ssh-config")}
    if path_prefix:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        ["bash", str(SYNC), TASK, str(tmp_path / "local") + "/", str(tmp_path / "remote") + "/"],
        env=env,
        capture_output=True,
        text=True,
    )


def snapshots(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_dir())


def test_copies_every_snapshot_with_unchanged_files_linked(dirs):
    tmp_path, _, remote = dirs

    result = run_sync(tmp_path)

    assert result.returncode == 0, result.stderr
    task = remote / TASK
    assert snapshots(task) == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert (task / "backup.log").read_text() == "log"
    inode = lambda p: (task / p).stat().st_ino  # noqa: E731
    assert inode("2026-01-01/sub/b") == inode("2026-02-01/sub/b") == inode("2026-03-01/sub/b")
    assert inode("2026-02-01/c") == inode("2026-03-01/c")
    assert inode("2026-02-01/a") != inode("2026-03-01/a")
    assert (task / "2026-03-01" / "a").read_text() == "changed"


def test_never_sends_all_snapshots_in_one_run_with_hard_links(dirs, tmp_path):
    """Memory use must not grow with the number of snapshots."""
    calls = tmp_path / "rsync-calls"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real = shutil.which("rsync")
    (bin_dir / "rsync").write_text(f'#!/bin/sh\necho "$*" >> "{calls}"\nexec "{real}" "$@"\n')
    (bin_dir / "rsync").chmod(0o755)

    assert run_sync(tmp_path, str(bin_dir)).returncode == 0

    lines = calls.read_text().splitlines()
    assert not any(" -H" in line or "--hard-links" in line for line in lines)
    assert sum("--link-dest" in line for line in lines) == 2


def test_log_lands_where_the_report_email_looks(dirs):
    tmp_path, task, _ = dirs

    run_sync(tmp_path)

    log = (task / f"{TASK}_sync_remote.log").read_text()
    assert "Syncing snapshot 2026-03-01 (unchanged files linked to 2026-02-01)" in log


def test_second_run_skips_complete_snapshots_but_syncs_the_newest(dirs):
    tmp_path, task, _ = dirs
    run_sync(tmp_path)

    result = run_sync(tmp_path)

    assert result.returncode == 0, result.stderr
    log = (task / f"{TASK}_sync_remote.log").read_text()
    assert "Snapshot 2026-01-01 is already on the remote" in log
    assert "Snapshot 2026-02-01 is already on the remote" in log
    assert "Syncing snapshot 2026-03-01" in log


def test_resends_a_snapshot_missing_on_the_remote(dirs):
    tmp_path, _, remote = dirs
    run_sync(tmp_path)
    shutil.rmtree(remote / TASK / "2026-01-01")

    assert run_sync(tmp_path).returncode == 0

    assert (remote / TASK / "2026-01-01" / "sub" / "b").read_text() == "b"


def test_removes_snapshots_that_retention_deleted_locally(dirs):
    tmp_path, task, remote = dirs
    run_sync(tmp_path)
    shutil.rmtree(task / "2026-01-01")

    assert run_sync(tmp_path).returncode == 0

    assert snapshots(remote / TASK) == ["2026-02-01", "2026-03-01"]
    assert (remote / TASK / "2026-02-01" / "sub" / "b").read_text() == "b"


def test_failure_is_reported_and_removes_nothing(dirs, tmp_path):
    _, task, remote = dirs
    run_sync(tmp_path)
    shutil.rmtree(task / "2026-01-01")
    # rsync fails for the newest snapshot only
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real = shutil.which("rsync")
    (bin_dir / "rsync").write_text(
        f'#!/bin/sh\ncase "$*" in *2026-03-01/) exit 23 ;; esac\nexec "{real}" "$@"\n'
    )
    (bin_dir / "rsync").chmod(0o755)

    result = run_sync(tmp_path, str(bin_dir))

    assert result.returncode == 23
    assert "Syncing snapshot 2026-03-01 failed" in result.stderr
    assert "2026-01-01" in snapshots(remote / TASK)
