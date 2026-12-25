"""A dated snapshot is always complete (#51).

backup.sh writes to .in-progress-<date> and renames it to the date only when
rsync completed; unchanged files are hard links made by rsync's --link-dest.
Retention and the sync leave anything that is not a dated folder alone.
"""

import fcntl
import hashlib
import os
import shutil
import signal
import subprocess
import time
from datetime import date
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "src" / "backup_server"
BACKUP = SCRIPTS / "backup.sh"
RETENTION = SCRIPTS / "delete_old_backups.sh"
SYNC = SCRIPTS / "sync_backup_to_remote.sh"

pytestmark = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")

YESTERDAY_ISH = "2020-01-01"


def _today() -> str:
    return date.today().isoformat()


@pytest.fixture
def setup(tmp_path):
    """A source folder with two files, and a task folder for its snapshots."""
    source = tmp_path / "source"
    (source / "sub").mkdir(parents=True)
    (source / "a").write_text("a")
    (source / "sub" / "b").write_text("b")
    name = f"Task-{tmp_path.name}"
    backups = tmp_path / "backups"
    return tmp_path, source, backups, name


def _env(tmp_path: Path, bin_dir: Path | None = None) -> dict:
    env = {**os.environ, "MNEMOSYNCE_SSH_CONFIG": str(tmp_path / "no-ssh-config")}
    if bin_dir:
        env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    return env


def _backup(setup, bin_dir: Path | None = None) -> subprocess.CompletedProcess:
    tmp_path, source, backups, name = setup
    return subprocess.run(
        ["bash", str(BACKUP), name, str(backups), str(source)],
        env=_env(tmp_path, bin_dir),
        capture_output=True,
        text=True,
    )


def _task(setup) -> Path:
    _, _, backups, name = setup
    return backups / name


def _entries(task: Path) -> list[str]:
    return sorted(p.name for p in task.iterdir() if p.is_dir())


def _rsync_that(tmp_path: Path, script: str) -> Path:
    """Put an rsync on PATH that runs *script*; $DEST is its last argument."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    rsync = bin_dir / "rsync"
    rsync.write_text(f'#!/bin/bash\nfor DEST; do :; done\n{script}\n')
    rsync.chmod(0o755)
    return bin_dir


def test_a_backup_is_a_dated_folder_and_nothing_else(setup):
    assert _backup(setup).returncode == 0

    task = _task(setup)
    assert _entries(task) == [_today()]
    assert (task / _today() / "sub" / "b").read_text() == "b"


def test_unchanged_files_are_links_to_the_previous_snapshot(setup):
    task = _task(setup)
    _backup(setup)
    (task / _today()).rename(task / YESTERDAY_ISH)
    (setup[1] / "a").write_text("changed")

    assert _backup(setup).returncode == 0

    old, new = task / YESTERDAY_ISH, task / _today()
    assert (new / "sub" / "b").stat().st_ino == (old / "sub" / "b").stat().st_ino
    assert (new / "a").stat().st_ino != (old / "a").stat().st_ino
    assert (old / "a").read_text() == "a"
    assert (new / "a").read_text() == "changed"


def test_a_change_of_permissions_stays_out_of_earlier_snapshots(setup):
    task = _task(setup)
    (setup[1] / "a").chmod(0o644)
    _backup(setup)
    (task / _today()).rename(task / YESTERDAY_ISH)
    (setup[1] / "a").chmod(0o600)

    assert _backup(setup).returncode == 0

    assert (task / YESTERDAY_ISH / "a").stat().st_mode & 0o777 == 0o644
    assert (task / _today() / "a").stat().st_mode & 0o777 == 0o600


def test_a_failed_second_run_leaves_the_days_snapshot_as_it_was(setup):
    tmp_path, source = setup[0], setup[1]
    task = _task(setup)
    _backup(setup)
    (source / "a").write_text("second run")
    # rsync writes part of the new backup, then fails
    bin_dir = _rsync_that(tmp_path, 'echo partial > "$DEST/a"; exit 23')

    assert _backup(setup, bin_dir).returncode != 0

    assert _entries(task) == [_today()]
    assert (task / _today() / "a").read_text() == "a"
    assert (task / _today() / "sub" / "b").read_text() == "b"


def test_a_second_run_that_completes_replaces_the_days_snapshot(setup):
    task = _task(setup)
    _backup(setup)
    (setup[1] / "a").write_text("second run")

    assert _backup(setup).returncode == 0

    assert _entries(task) == [_today()]
    assert (task / _today() / "a").read_text() == "second run"
    assert "Replaced the snapshot of" in (task / "backup.log").read_text()


def _lock(task: Path) -> Path:
    """The lock file of backup.sh for a task's folder."""
    key = hashlib.sha256(f"{task.resolve()}\n".encode()).hexdigest()[:16]
    return Path(f"/tmp/mnemosynce-backup-{key}.lock")


def test_a_second_backup_of_the_same_folder_is_refused(setup, tmp_path):
    """Also when it reaches the store by another path; a task of the same name in a store of its
    own, as another installation has it, is backed up."""
    _tmp, source, backups, name = setup
    _task(setup).mkdir(parents=True)
    (tmp_path / "link").symlink_to(backups)
    with open(_lock(_task(setup)), "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        for store in (backups, tmp_path / "link"):
            refused = _backup((tmp_path, source, store, name))
            assert refused.returncode == 1
            assert f"Another backup is already running for {name}" in str(refused.stderr)
        assert _entries(_task(setup)) == []
        other = tmp_path / "other"
        assert _backup((tmp_path, source, other, name)).returncode == 0
        assert _entries(other / name) == [_today()]
    assert _backup(setup).returncode == 0
    assert not _lock(_task(setup)).exists()


def _wait_until_unlocked(lock: Path, seconds: float = 10) -> None:
    """Wait until no process holds backup.sh's lock on *lock*.

    The children of backup.sh (rsync, and here its ``sleep``) inherit the
    locked file descriptor. After SIGKILL to the process group, ``wait()``
    returns when bash is gone, while a child may still be exiting and hold the
    lock for a moment; a restart of the container has no such moment.
    """
    deadline = time.monotonic() + seconds
    with open(lock, "a") as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                assert time.monotonic() < deadline, f"{lock} is still locked"
                time.sleep(0.05)
                continue
            fcntl.flock(f, fcntl.LOCK_UN)
            return


def test_a_backup_that_is_stopped_leaves_no_dated_folder(setup):
    tmp_path = setup[0]
    task = _task(setup)
    started = tmp_path / "started"
    bin_dir = _rsync_that(tmp_path, f'echo partial > "$DEST/a"; touch "{started}"; sleep 60')
    proc = subprocess.Popen(
        ["bash", str(BACKUP), setup[3], str(setup[2]), str(setup[1])],
        env=_env(tmp_path, bin_dir),
        start_new_session=True,
    )
    try:
        for _ in range(100):
            if started.exists():
                break
            time.sleep(0.05)
        assert started.exists()
    finally:
        os.killpg(proc.pid, signal.SIGKILL)  # as a restart of the container would
        proc.wait()
    _wait_until_unlocked(_lock(task))

    assert _entries(task) == [f".in-progress-{_today()}"]

    # The next backup removes what was left, and makes a complete snapshot
    assert _backup(setup).returncode == 0
    assert _entries(task) == [_today()]
    assert (task / _today() / "a").read_text() == "a"
    assert "left by a backup or retention that was stopped" in (task / "backup.log").read_text()


def test_a_snapshot_stopped_between_the_renames_gets_its_name_back(setup):
    task = _task(setup)
    _backup(setup)
    # Stopped after the day's snapshot stepped aside, before the new one took its name
    (task / _today()).rename(task / f".replaced-{YESTERDAY_ISH}")

    assert _backup(setup).returncode == 0

    assert _entries(task) == [YESTERDAY_ISH, _today()]
    assert (task / YESTERDAY_ISH / "a").read_text() == "a"


def test_a_replaced_snapshot_whose_date_exists_is_removed(setup):
    task = _task(setup)
    _backup(setup)
    shutil.copytree(task / _today(), task / f".replaced-{_today()}")

    assert _backup(setup).returncode == 0

    assert _entries(task) == [_today()]


def test_retention_leaves_a_backup_in_progress_alone(setup):
    tmp_path = setup[0]
    task = _task(setup)
    (task / _today()).mkdir(parents=True)  # kept, so the keep list is not empty
    (task / YESTERDAY_ISH).mkdir()  # outside every window: deleted
    (task / f".in-progress-{_today()}").mkdir()

    subprocess.run(
        ["bash", str(RETENTION), setup[3], str(setup[2]), str(tmp_path / "retention.log")],
        env=_env(tmp_path),
        check=True,
        capture_output=True,
    )

    assert _entries(task) == [f".in-progress-{_today()}", _today()]


def test_the_sync_never_sends_a_backup_in_progress(setup):
    tmp_path = setup[0]
    task = _task(setup)
    _backup(setup)
    (task / f".in-progress-{_today()}").mkdir()
    (task / f".replaced-{YESTERDAY_ISH}").mkdir()
    remote = tmp_path / "remote"
    remote.mkdir()

    result = subprocess.run(
        ["bash", str(SYNC), setup[3], str(setup[2]) + "/", str(remote) + "/"],
        env=_env(tmp_path),
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert _entries(remote / setup[3]) == [_today()]
