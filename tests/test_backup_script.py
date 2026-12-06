"""backup.sh passes Mnemosynce's SSH config to rsync."""

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "src" / "backup_server" / "backup.sh"


def _run_backup(tmp_path: Path, ssh_config: Path) -> list[str]:
    """Run backup.sh with a fake rsync on PATH and return the arguments it got."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    args_file = tmp_path / "rsync-args"
    fake = bin_dir / "rsync"
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{args_file}"\n')
    fake.chmod(0o755)

    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "MNEMOSYNCE_SSH_CONFIG": str(ssh_config),
    }
    subprocess.run(
        ["bash", str(SCRIPT), "Task", str(tmp_path / "backups"), "user@host:/home/user"],
        env=env,
        check=True,
        capture_output=True,
    )
    return args_file.read_text().splitlines()


def test_uses_ssh_config_when_present(tmp_path):
    ssh_config = tmp_path / "ssh_config"
    ssh_config.write_text("Host *\n")

    args = _run_backup(tmp_path, ssh_config)

    assert args[args.index("-e") + 1] == f"ssh -F {ssh_config}"


def test_plain_ssh_without_ssh_config(tmp_path):
    args = _run_backup(tmp_path, tmp_path / "missing")

    assert "-e" not in args
    assert args[-2] == "user@host:/home/user/"
