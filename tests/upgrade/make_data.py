"""Make the data of a release, for the upgrade test (``tests/test_upgrade.py``).

Run from the repository, with the release that was just tagged::

    uv run python tests/upgrade/make_data.py v0.11.0

It checks the tag out in a git worktree and runs that release's own code, in
its own environment, to set Mnemosynce up as a user would end up with it: a
configuration with its history, a schedule, a finished setup, an SSH key tied
to a host and a trusted host key, and a run history made by real backups of
local folders, with a failed run, a missed run, a restore and a check. A
release that has them also leaves a pinned snapshot, a copy of the settings on
the remote store, and a trial of a restore of each task and of that copy. The
result is kept in ``tests/upgrade/<tag>/``:

- ``data/``: the data folder (``DATA_ROOT``), as the release left it.
- ``store/`` and ``remote/``: the local and the remote store, with the
  snapshots the release made.
- ``sources/``: the folders that were backed up.
- ``expected.json``: what the release wrote, for the test to find again.

The folder the release ran in is written as ``@ROOT@`` in every text file,
and the private SSH keys are left out, so no key is committed: the test puts
a new key pair where they were. So is the key of the copy of the settings, for
which ``@KEY@`` is there; its password is random and kept nowhere, so nobody
can open the copy. The run history keeps the paths it stored,
as a user's does after a move.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
ROOT_MARK = "@ROOT@"
KEY_MARK = "@KEY@"
PIN_NOTE = "Before the move"

# The configuration the release starts with, and the edit that follows it
CONFIG = """\
# Made by tests/upgrade/make_data.py
dir_backup_local: @ROOT@/store
dir_backup_remote: @ROOT@/remote
email_sender: backup@example.com
email_report: me@example.com
email_when: failures
schedule:
  cron: "0 3 * * *"
  enabled: true
tasks:
  - name: photos
    dir_source: @ROOT@/sources/photos/
    excludes:
      - "*.tmp"
  - name: documents
    dir_source: @ROOT@/sources/documents/
"""

EDIT = """\
    schedule:
      cron: "30 4 * * 0"
      enabled: true
    stale_after_days: 10
    sync_bandwidth_limit: 5M
"""

KEY = "id_ed25519_pc"
HOST = "pc.example"


def _sources(root: Path) -> None:
    files = {
        "photos/2026/beach.jpg": "not really a photo\n",
        "photos/2026/forest.jpg": "not really a photo either\n",
        "photos/cache.tmp": "left out by the excludes\n",
        "documents/letters/landlord.txt": "Dear landlord,\n",
        "documents/taxes.csv": "year,amount\n2026,0\n",
    }
    for name, text in files.items():
        path = root / "sources" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def _has(module: str) -> bool:
    """Whether the release has *module*: what an older one did not have, it cannot leave behind."""
    return importlib.util.find_spec(module) is not None


def inside(root: Path, src: Path) -> None:
    """Set Mnemosynce up in *root* with the code in *src*: run by the
    release's own Python, from ``main`` below."""
    data = root / "data"
    data.mkdir(parents=True)
    # In UTC, the time zone of the tests: a snapshot of today is never of tomorrow there
    os.environ.update({"DATA_ROOT": str(data), "APP_ENV": "development", "TZ": "UTC"})
    time.tzset()
    sys.path.insert(0, str(src))
    os.chdir(root)  # the engine writes its log.json in the current folder

    from backup_server import main as engine
    from backup_server.check import REMOTE, Check
    from backup_server.database import LogDB
    from config import key_hosts
    from config.config import DevelopmentConfig
    from web.app import create_app
    from web.config_history import write_config
    from web.setup_state import mark_connection_tested, mark_setup_complete

    class Config(DevelopmentConfig):
        TESTING = True  # no scheduler thread
        DATA_ROOT = data
        CONFIG_PATH = data / "backup_config.yml"
        DB_PATH = data / "log.db"
        SSH_KEY_DIR = data / "ssh"
        KNOWN_HOSTS_PATH = data / "ssh" / "known_hosts"
        SSH_CONFIG_PATH = data / "ssh" / "ssh_config"

    cfg = Config()
    cfg.SSH_KEY_DIR.mkdir(parents=True, exist_ok=True)
    app = create_app(cfg)
    _sources(root)

    # The configuration, as the setup wizard saves it, then an edit in the editor
    text = CONFIG.replace(ROOT_MARK, str(root))
    write_config(cfg.CONFIG_PATH, text, "setup")
    edited = text.replace("    dir_source: " + str(root) + "/sources/documents/\n",
                          "    dir_source: " + str(root) + "/sources/documents/\n" + EDIT)
    write_config(cfg.CONFIG_PATH, edited, "editor")

    # An SSH key tied to a host, and the host's key trusted
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-f", str(cfg.SSH_KEY_DIR / KEY),
                    "-C", "mnemosynce", "-N", "", "-q"], check=True)
    key_hosts.tie(cfg.SSH_KEY_DIR, KEY, [HOST])
    host_key = root / "host_key"
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-f", str(host_key), "-N", "", "-q"],
                   check=True)
    kind, blob = host_key.with_suffix(".pub").read_text().split()[:2]
    cfg.KNOWN_HOSTS_PATH.write_text(f"{HOST} {kind} {blob}\n")
    key_hosts.write_ssh_config(cfg.SSH_KEY_DIR)

    with app.app_context():
        mark_connection_tested(HOST)
        mark_setup_complete()

    # A recovery password, so each backup below sends a copy of the settings
    if _has("backup_server.settings_copy"):
        from backup_server import settings_copy
        settings_copy.choose(data, secrets.token_urlsafe(), "upgrade-test")

    # Real backups of both tasks, twice, the engine's way
    engine.get_config = lambda: cfg
    for _ in range(2):
        engine.main(file_config=str(cfg.CONFIG_PATH), mail_settings={})

    with LogDB(str(cfg.DB_PATH)) as log_db:
        # A run that failed, as the engine stores one
        now = __import__("time").time()
        log_db.add_task_run({
            "name": "photos", "success": False, "dt_task_start": now - 7200,
            "dt_task_end": now - 7100,
            "steps": [{"step": "backup", "dir_from": str(root / "sources/photos/"),
                       "dir_to": str(root / "store/photos"), "success": False,
                       "dt_start": now - 7200, "dt_end": now - 7100,
                       "time_elapsed": "00:01:40", "message": "rsync failed"}],
        })
        # After its last run, so the dashboard still warns of it
        log_db.add_missed_run("documents", now, "down")
        snapshot = sorted(p.name for p in (root / "store" / "photos").iterdir()
                          if p.is_dir() and p.name[:1].isdigit())[-1]
        id_restore = log_db.start_restore("photos", now - 600, snapshot, "2026/beach.jpg",
                                          str(root / "sources/photos/2026"), "copy")
        log_db.end_restore(id_restore, {"success": True, "dt_end": now - 590, "files": 1,
                                        "bytes": 19, "message": None})
        check = Check(task="photos", snapshot=snapshot, against=REMOTE,
                      task_dir=root / "store" / "photos",
                      dir_source=str(root / "sources/photos/"), dir_remote=str(root / "remote"),
                      ssh_config_file=None, monthly=True)
        id_check = log_db.start_check("photos", check.now(), snapshot, REMOTE, monthly=True)
        log_db.end_check(id_check, check.run())
        if _has("web.trials"):
            from web.config_file import read_config
            from web.trials import trials
            for trial in trials(app, read_config(app)):
                id_trial = log_db.trials.start(trial.task, trial.now(), monthly=True)
                log_db.trials.end(id_trial, trial.run())

    # After the backups: while the snapshot of today is pinned, there is no new one
    if _has("backup_server.pins"):
        from backup_server import pins
        pins.write(root / "store" / "photos", {snapshot: PIN_NOTE})


def _counts(db: Path) -> dict:
    con = sqlite3.connect(db)
    try:
        def per_task(table: str) -> dict:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone():
                return {}
            return dict(con.execute(
                f"SELECT id_task, COUNT(*) FROM {table} GROUP BY id_task").fetchall())
        return {
            # One row per step: a run is a task and the time it started
            "task_runs": dict(con.execute(
                "SELECT id_task, COUNT(DISTINCT dt_task_start) FROM task_run "
                "GROUP BY id_task").fetchall()),
            "failed_runs": dict(con.execute(
                "SELECT id_task, COUNT(DISTINCT dt_task_start) FROM task_run "
                "WHERE success_task = 0 GROUP BY id_task").fetchall()),
            "restores": per_task("restore_run"),
            "checks": per_task("check_run"),
            "trials": per_task("trial_run"),
        }
    finally:
        con.close()


def _keep(root: Path, out: Path, version: str) -> None:
    """Copy what the release made in *root* to *out*, with *root* written as
    ``@ROOT@`` and without the private keys and the key of the copy of the settings."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for part in ("data", "store", "remote", "sources"):
        shutil.copytree(root / part, out / part, symlinks=True)
    for lock in (out / "data").glob(".*.lock"):
        lock.unlink()
    copy = out / "data" / "settings_copy.json"
    settings = json.loads(copy.read_text()) if copy.exists() else None
    if settings:
        copy.write_text(json.dumps({**settings, "key": KEY_MARK}, indent=2) + "\n")
    ssh = out / "data" / "ssh"
    for public in ssh.glob("*.pub"):
        public.with_suffix("").unlink()
    for path in out.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.suffix != ".db":
            try:
                text = path.read_text()
            except UnicodeDecodeError:
                continue
            if str(root) in text:
                path.write_text(text.replace(str(root), ROOT_MARK))
    for link in [p for p in out.rglob("*") if p.is_symlink()]:
        target = os.readlink(link)
        if str(root) in target:
            link.unlink()
            link.symlink_to(target.replace(str(root), ROOT_MARK))
    data = root / "data"
    expected = {
        "version": version.lstrip("v"),
        "tasks": ["photos", "documents"],
        "schedules": {"photos": "0 3 * * *", "documents": "30 4 * * 0"},
        "config_versions": len(list((data / "config_history").glob("*.yml"))),
        "keys": {KEY: [HOST]},
        "trusted_hosts": [HOST],
        "snapshots": {task: sorted(p.name for p in (root / "store" / task).iterdir()
                                   if p.is_dir() and p.name[:1].isdigit())
                      for task in ("photos", "documents")},
        "pins": {path.parent.name: json.loads(path.read_text())
                 for path in sorted((root / "store").glob("*/pins.json"))},
        "settings_copy": bool(settings),
        **_counts(data / "log.db"),
    }
    (out / "expected.json").write_text(json.dumps(expected, indent=2, sort_keys=True) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag", help="the release's tag, such as v0.11.0")
    parser.add_argument("--inside", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--src", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inside:
        inside(args.inside, args.src)
        return

    with tempfile.TemporaryDirectory(prefix="mnemosynce-upgrade-") as tmp:
        tree, root = Path(tmp) / "tree", Path(tmp) / "root"
        subprocess.run(["git", "-C", str(REPO), "worktree", "add", "--detach", str(tree),
                        args.tag], check=True)
        try:
            root.mkdir()
            subprocess.run(["uv", "run", "--project", str(tree), "--frozen", "python",
                            str(Path(__file__).resolve()), args.tag, "--inside", str(root),
                            "--src", str(tree / "src")], check=True)
            _keep(root, HERE / args.tag, args.tag)
        finally:
            subprocess.run(["git", "-C", str(REPO), "worktree", "remove", "--force",
                            str(tree)], check=True)
    print(f"Kept in {HERE / args.tag}")


if __name__ == "__main__":
    main()
