"""backup.sh and sync_backup_to_remote.sh pass Mnemosynce's SSH config to rsync."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "src" / "backup_server"
BACKUP = SCRIPTS / "backup.sh"
SYNC = SCRIPTS / "sync_backup_to_remote.sh"

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


def _snapshot_name(tmp_path: Path) -> str:
    """A snapshot name unique to this test: backup.sh locks /tmp/<name>.lock,
    so tests run in parallel must not share one."""
    return f"Task-{tmp_path.name}"


def _fake(bin_dir: Path, name: str, args_file: Path, exit_code: int = 0) -> None:
    """Put a fake *name* on PATH that writes its arguments, one per line."""
    bin_dir.mkdir(exist_ok=True)
    fake = bin_dir / name
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{args_file}"\nexit {exit_code}\n')
    fake.chmod(0o755)


def _backup_cmd(tmp_path: Path) -> list[str]:
    backups = str(tmp_path / "backups")
    return ["bash", str(BACKUP), _snapshot_name(tmp_path), backups, "user@host:/home/user"]


def _env(bin_dir: Path, ssh_config: Path) -> dict:
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "MNEMOSYNCE_SSH_CONFIG": str(ssh_config),
    }


def _run_backup_with_fake_rsync(tmp_path: Path, ssh_config: Path) -> list[str]:
    """Run backup.sh with a fake rsync on PATH and return the arguments it got."""
    bin_dir = tmp_path / "bin"
    args_file = tmp_path / "rsync-args"
    _fake(bin_dir, "rsync", args_file)
    subprocess.run(
        _backup_cmd(tmp_path),
        env=_env(bin_dir, ssh_config),
        check=True,
        capture_output=True,
    )
    return args_file.read_text().splitlines()


def test_uses_ssh_config_when_present(tmp_path):
    ssh_config = tmp_path / "ssh_config"
    ssh_config.write_text("Host *\n")

    args = _run_backup_with_fake_rsync(tmp_path, ssh_config)

    assert args[args.index("-e") + 1] == (
        f"ssh -o BatchMode=yes -o ConnectTimeout=10 -F '{ssh_config}'"
    )


def test_ssh_without_ssh_config_still_has_a_time_limit(tmp_path):
    """Without an SSH config ssh uses its defaults, but still gives up
    connecting to a host that is off, and never asks for a password."""
    args = _run_backup_with_fake_rsync(tmp_path, tmp_path / "missing")

    assert args[args.index("-e") + 1] == "ssh -o BatchMode=yes -o ConnectTimeout=10"
    assert args[-2] == "user@host:/home/user/"


@needs_rsync
@pytest.mark.parametrize("folder", ["with space", "it's here"])
def test_backup_hands_ssh_the_whole_config_path(tmp_path, folder):
    """The real rsync splits -e on spaces; ssh must still get the full path."""
    config_dir = tmp_path / folder
    config_dir.mkdir()
    ssh_config = config_dir / "ssh config"
    ssh_config.write_text("Host *\n")
    bin_dir = tmp_path / "bin"
    args_file = tmp_path / "ssh-args"
    _fake(bin_dir, "ssh", args_file, exit_code=255)  # rsync then gives up

    subprocess.run(
        _backup_cmd(tmp_path),
        env=_env(bin_dir, ssh_config),
        capture_output=True,
    )

    args = args_file.read_text().splitlines()
    assert args[args.index("-F") + 1] == str(ssh_config)
    assert args[:4] == ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]


@needs_rsync
def test_sync_uses_configured_ssh_config(tmp_path):
    """The sync step takes the config path from MNEMOSYNCE_SSH_CONFIG, quoted."""
    ssh_config = tmp_path / "with space" / "ssh_config"
    ssh_config.parent.mkdir()
    ssh_config.write_text("Host *\n")
    name = _snapshot_name(tmp_path)
    (tmp_path / "backups" / name).mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    args_file = tmp_path / "ssh-args"
    _fake(bin_dir, "ssh", args_file, exit_code=255)

    subprocess.run(
        ["bash", str(SYNC), name, str(tmp_path / "backups"), "user@host:/remote/"],
        env=_env(bin_dir, ssh_config),
        cwd=tmp_path,
        capture_output=True,
    )

    args = args_file.read_text().splitlines()
    assert args[args.index("-F") + 1] == str(ssh_config)
    assert args[:4] == ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
