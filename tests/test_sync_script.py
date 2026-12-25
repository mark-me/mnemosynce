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


def run_sync(
    tmp_path: Path, path_prefix: str | None = None, remote: Path | None = None
) -> subprocess.CompletedProcess:
    env = {**os.environ, "MNEMOSYNCE_SSH_CONFIG": str(tmp_path / "no-ssh-config")}
    if path_prefix:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    remote = remote or tmp_path / "remote"
    return subprocess.run(
        ["bash", str(SYNC), TASK, str(tmp_path / "local") + "/", str(remote) + "/"],
        env=env,
        capture_output=True,
        text=True,
    )


def snapshots(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_dir())


CALL_END = "--end-of-call--"


def recording_rsync(tmp_path: Path, fail_on: str | None = None) -> tuple[Path, Path]:
    """Put an rsync on PATH that records every call's arguments and runs the
    real rsync, or exits 23 when an argument ends with *fail_on*.

    Returns:
        The bin folder for run_sync and the file the calls are recorded in.
    """
    calls = tmp_path / "rsync-calls"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    real = shutil.which("rsync")
    fail = f'case "$*" in *{fail_on}) exit 23 ;; esac\n' if fail_on else ""
    (bin_dir / "rsync").write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" "{CALL_END}" >> "{calls}"\n{fail}exec "{real}" "$@"\n'
    )
    (bin_dir / "rsync").chmod(0o755)
    return bin_dir, calls


def recorded_calls(calls: Path) -> list[list[str]]:
    """The arguments of each recorded rsync call."""
    result, current = [], []
    for arg in calls.read_text().splitlines():
        if arg == CALL_END:
            result.append(current)
            current = []
        else:
            current.append(arg)
    return result


def preserves_hard_links(args: list[str]) -> bool:
    """True when the arguments ask rsync to preserve hard links: --hard-links,
    or H in a bundle of short options such as -azH."""
    return any(
        a == "--hard-links" or (a.startswith("-") and not a.startswith("--") and "H" in a[1:])
        for a in args
    )


def synced_snapshots(calls: list[list[str]]) -> list[str]:
    """Snapshots whose contents rsync was asked to send, in order."""
    names = []
    for args in calls:
        for arg in args:
            name = arg.rstrip("/").rsplit("/", 1)[-1]
            if arg.endswith("/") and f"/{TASK}/{name}/" in arg and name[:4].isdigit():
                names.append(name)
                break
    return names


def test_hard_link_check_sees_bundled_options():
    assert preserves_hard_links(["-azH", "src/", "dst/"])
    assert preserves_hard_links(["--hard-links"])
    assert not preserves_hard_links(["-azh", "--numeric-ids", "/H/path/"])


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
    bin_dir, calls = recording_rsync(tmp_path)

    assert run_sync(tmp_path, str(bin_dir)).returncode == 0

    recorded = recorded_calls(calls)
    assert not any(preserves_hard_links(args) for args in recorded)
    assert sum(any(a.startswith("--link-dest") for a in args) for args in recorded) == 2


def test_log_lands_where_the_report_email_looks(dirs):
    tmp_path, task, _ = dirs

    run_sync(tmp_path)

    log = (task / f"{TASK}_sync_remote.log").read_text()
    assert "Syncing snapshot 2026-03-01 (unchanged files linked to 2026-02-01)" in log


def test_second_run_skips_complete_snapshots_but_syncs_the_newest(dirs):
    tmp_path, task, _ = dirs
    run_sync(tmp_path)
    bin_dir, calls = recording_rsync(tmp_path)

    result = run_sync(tmp_path, str(bin_dir))

    assert result.returncode == 0, result.stderr
    assert synced_snapshots(recorded_calls(calls)) == ["2026-03-01"]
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

    # It is still known as sent by this store, so the next sync removes it
    assert run_sync(tmp_path).returncode == 0
    assert snapshots(remote / TASK) == ["2026-02-01", "2026-03-01"]


def _empty_local_store(task: Path) -> None:
    """A new drive, or the folder under one that is not mounted, with the
    snapshot of the backup that runs next."""
    shutil.rmtree(task)
    (task / "2026-04-01").mkdir(parents=True)
    (task / "2026-04-01" / "a").write_text("new")


def test_an_empty_local_store_leaves_the_snapshots_on_the_remote(dirs):
    """They may be the only copy (#222), after the first backup and the ones
    that follow."""
    tmp_path, task, remote = dirs
    run_sync(tmp_path)
    _empty_local_store(task)

    assert run_sync(tmp_path).returncode == 0

    earlier = ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert snapshots(remote / TASK) == [*earlier, "2026-04-01"]
    assert (remote / TASK / "2026-01-01" / "sub" / "b").read_text() == "b"
    log = (task / f"{TASK}_sync_remote.log").read_text()
    assert "Leaving snapshot 2026-01-01 on the remote" in log

    # What the new store sent itself follows its retention as before
    (task / "2026-05-01").mkdir()
    assert run_sync(tmp_path).returncode == 0
    shutil.rmtree(task / "2026-04-01")
    assert run_sync(tmp_path).returncode == 0
    assert snapshots(remote / TASK) == [*earlier, "2026-05-01"]


def test_the_list_of_sent_snapshots_is_not_on_the_remote(dirs):
    """Copied back to a new local store with one of its snapshots, it would
    have the others removed. A copy an earlier version sent goes."""
    tmp_path, task, remote = dirs
    run_sync(tmp_path)
    shutil.copy(task / "synced_remote.lst", remote / TASK / "synced_remote.lst")

    assert run_sync(tmp_path).returncode == 0

    assert (task / "synced_remote.lst").exists()
    assert not (remote / TASK / "synced_remote.lst").exists()
    assert (remote / TASK / "backup.log").exists()


def test_a_removal_that_is_cut_short_leaves_nothing_that_looks_whole(dirs, tmp_path):
    """The snapshot loses its date before its files go, and the next sync
    removes the rest."""
    _, task, remote = dirs
    run_sync(tmp_path)
    shutil.rmtree(task / "2026-01-01")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real = shutil.which("rm")
    (bin_dir / "rm").write_text(
        f'#!/bin/sh\ncase "$*" in *in-progress-2026-01-01) exit 1 ;; esac\nexec "{real}" "$@"\n'
    )
    (bin_dir / "rm").chmod(0o755)

    result = run_sync(tmp_path, str(bin_dir))

    assert result.returncode != 0
    assert "Removing snapshot 2026-01-01 from the remote failed" in result.stderr
    assert snapshots(remote / TASK) == [".in-progress-2026-01-01", "2026-02-01", "2026-03-01"]
    assert run_sync(tmp_path).returncode == 0
    assert snapshots(remote / TASK) == ["2026-02-01", "2026-03-01"]


def test_removes_a_snapshot_with_a_folder_that_cannot_be_written(dirs, tmp_path):
    """The files it shares with other snapshots keep their permissions."""
    _, task, remote = dirs
    for day in ("2026-01-01", "2026-02-01", "2026-03-01"):
        (task / day / "sub").chmod(0o555)
    (task / "2026-03-01" / "sub" / "b").chmod(0o444)
    try:
        assert run_sync(tmp_path).returncode == 0
        (task / "2026-01-01" / "sub").chmod(0o755)
        shutil.rmtree(task / "2026-01-01")
        assert run_sync(tmp_path).returncode == 0
        assert snapshots(remote / TASK) == ["2026-02-01", "2026-03-01"]
        assert (remote / TASK / "2026-02-01" / "sub" / "b").stat().st_mode & 0o777 == 0o444
    finally:
        for folder in tmp_path.glob("*/Task/*/sub"):
            folder.chmod(0o755)


def test_failed_snapshot_is_not_the_base_for_the_next(dirs, tmp_path):
    """A snapshot whose transfer failed is not known to be complete on the
    remote, so the next snapshot links to the last complete one instead."""
    _, task, _ = dirs
    run_sync(tmp_path)
    (task / "synced_remote.lst").unlink()  # send every snapshot again
    # The destination is the snapshot's folder in progress
    bin_dir, calls = recording_rsync(tmp_path, fail_on=".in-progress-2026-02-01/")

    result = run_sync(tmp_path, str(bin_dir))

    assert result.returncode == 23
    third = next(
        args for args in recorded_calls(calls) if any(a.endswith("/2026-03-01/") for a in args)
    )
    assert "--link-dest=../2026-01-01" in third


def test_new_destination_gets_every_snapshot(dirs, tmp_path):
    """The list of complete snapshots belongs to one destination: a folder of
    the same name at a new destination is not taken as complete."""
    _, task, _ = dirs
    run_sync(tmp_path)
    other = tmp_path / "other-remote"
    (other / TASK / "2026-01-01").mkdir(parents=True)  # same name, nothing in it

    result = run_sync(tmp_path, remote=other)

    assert result.returncode == 0, result.stderr
    assert (other / TASK / "2026-01-01" / "sub" / "b").read_text() == "b"
    log = (task / f"{TASK}_sync_remote.log").read_text()
    assert "destination changed" in log
    header = (task / "synced_remote.lst").read_text().splitlines()[0]
    assert header == f"# destination: {other}/{TASK}"


# --- a snapshot gets its date on the remote only when it arrived (#81) -------


def entries(folder: Path) -> list[str]:
    """Every folder, the hidden ones included."""
    return sorted(p.name for p in folder.iterdir() if p.is_dir())


def test_the_remote_only_holds_complete_snapshots(dirs, tmp_path):
    _, _, remote = dirs

    assert run_sync(tmp_path).returncode == 0

    assert entries(remote / TASK) == ["2026-01-01", "2026-02-01", "2026-03-01"]
    unchanged = [remote / TASK / s / "sub" / "b" for s in ("2026-01-01", "2026-03-01")]
    assert unchanged[0].stat().st_ino == unchanged[1].stat().st_ino


def test_a_failed_resend_leaves_the_snapshot_on_the_remote_as_it_was(dirs, tmp_path):
    """The newest snapshot is sent again after a second backup that day; when
    that fails, the remote keeps the complete version it had."""
    _, task, remote = dirs
    run_sync(tmp_path)
    (task / "2026-03-01" / "a").unlink()
    (task / "2026-03-01" / "a").write_text("second backup")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real = shutil.which("rsync")
    # rsync writes part of the new version, then fails
    (bin_dir / "rsync").write_text(
        '#!/bin/sh\nfor last; do :; done\ncase "$last" in *.in-progress-2026-03-01/)\n'
        '  mkdir -p "$last" && echo partial > "$last/a"; exit 23 ;;\nesac\n'
        f'exec "{real}" "$@"\n'
    )
    (bin_dir / "rsync").chmod(0o755)

    assert run_sync(tmp_path, str(bin_dir)).returncode == 23

    assert (remote / TASK / "2026-03-01" / "a").read_text() == "changed"
    # The next sync removes what was left, and sends the new version
    assert run_sync(tmp_path).returncode == 0
    assert entries(remote / TASK) == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert (remote / TASK / "2026-03-01" / "a").read_text() == "second backup"


def test_a_resend_links_unchanged_files_to_the_version_on_the_remote(dirs, tmp_path):
    _, task, remote = dirs
    run_sync(tmp_path)
    before = (remote / TASK / "2026-03-01" / "c").stat().st_ino
    (task / "2026-03-01" / "d").write_text("new")

    assert run_sync(tmp_path).returncode == 0

    assert (remote / TASK / "2026-03-01" / "c").stat().st_ino == before
    assert (remote / TASK / "2026-03-01" / "d").read_text() == "new"


def test_a_stopped_sync_is_cleaned_up_by_the_next(dirs, tmp_path):
    _, _, remote = dirs
    run_sync(tmp_path)
    (remote / TASK / ".in-progress-2026-03-01").mkdir()
    # Stopped between the two renames: the complete snapshot stepped aside
    (remote / TASK / "2026-02-01").rename(remote / TASK / ".replaced-2026-02-01")

    assert run_sync(tmp_path).returncode == 0

    assert entries(remote / TASK) == ["2026-01-01", "2026-02-01", "2026-03-01"]
    log = (dirs[1] / f"{TASK}_sync_remote.log").read_text()
    assert "Removing .in-progress-2026-03-01" in log
    assert "Restoring 2026-02-01 from .replaced-2026-02-01" in log


def test_over_ssh_the_renames_run_on_the_remote(dirs, tmp_path):
    """An ssh on PATH that runs the remote command locally, as sshd would run
    it through the user's shell; a quote and a space in the remote path must
    survive that."""
    remote = tmp_path / "it's remote"
    remote.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "ssh").write_text(
        "#!/bin/sh\n"
        "while [ $# -gt 0 ]; do\n"
        '  case "$1" in -F|-o|-l|-p) shift 2 ;; -*) shift ;; *) break ;; esac\n'
        "done\n"
        'shift  # the host\n'
        'exec sh -c "$*"\n'
    )
    (bin_dir / "ssh").chmod(0o755)
    env = {
        **os.environ,
        "MNEMOSYNCE_SSH_CONFIG": str(tmp_path / "no-ssh-config"),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
    }

    result = subprocess.run(
        ["bash", str(SYNC), TASK, str(tmp_path / "local") + "/", f"fakehost:{remote}/"],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert entries(remote / TASK) == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert (remote / TASK / "2026-03-01" / "a").read_text() == "changed"
