"""An update keeps what a release left behind: the upgrade test.

``tests/upgrade/<tag>/`` holds the data folder, the stores and the sources as
a release made them, by running that release's own code
(``tests/upgrade/make_data.py``). Each test starts this version on a copy:
the configuration still passes, the schedule still runs, setup is still
finished, the run history, the history of the configuration and the keys are
still there, every page opens, and every task still runs, on top of the
snapshots the release made. See "What stays stable" in the user guide.
"""

from __future__ import annotations

import base64
import json
import secrets
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backup_server import export_file, pins, settings_copy
from backup_server import main as engine
from backup_server.config_file import ConfigFile
from backup_server.database import LogDB
from config import key_hosts
from config.config import TestConfig
from config.version import app_version
from web import scheduler
from web.app import create_app
from web.config_history import versions
from web.config_save import config_errors
from web.dashboard_data import get_task_history
from web.setup_state import get_setup_status

UPGRADE = Path(__file__).parent / "upgrade"
RELEASES = sorted(p.name for p in UPGRADE.iterdir() if (p / "expected.json").is_file())
ROOT_MARK = "@ROOT@"
KEY_MARK = "@KEY@"

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


def test_there_is_data_of_a_release():
    assert RELEASES, "tests/upgrade/ holds no release: run tests/upgrade/make_data.py"


def _install(release: str, root: Path) -> dict:
    """Copy the data of *release* to *root*, as it was where it was made."""
    shutil.copytree(UPGRADE / release, root, symlinks=True)
    for path in root.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.suffix != ".db":
            try:
                text = path.read_text()
            except UnicodeDecodeError:
                continue
            if ROOT_MARK in text:
                path.write_text(text.replace(ROOT_MARK, str(root)))
    # The private keys are not committed: a new pair where each one was
    for public in (root / "data" / "ssh").glob("*.pub"):
        key = Ed25519PrivateKey.generate()
        private = public.with_suffix("")
        private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                              serialization.PrivateFormat.OpenSSH,
                                              serialization.NoEncryption()))
        private.chmod(0o600)
        public.write_bytes(key.public_key().public_bytes(
            serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH) + b" mnemosynce\n")
    # Nor is the key of the copy of the settings: another one, as if that was chosen
    copy = root / "data" / settings_copy.FILE
    if copy.exists():
        assert KEY_MARK in (text := copy.read_text())
        copy.write_text(text.replace(KEY_MARK, base64.b64encode(secrets.token_bytes(32)).decode()))
    return json.loads((root / "expected.json").read_text())


@pytest.fixture(params=RELEASES)
def upgraded(request, tmp_path):
    """This version, started on the data of a release."""
    root = tmp_path / "root"
    expected = _install(request.param, root)
    data = root / "data"
    cfg = TestConfig()
    cfg.DATA_ROOT = data
    cfg.CONFIG_PATH = data / "backup_config.yml"
    cfg.DB_PATH = data / "log.db"
    cfg.SSH_KEY_DIR = data / "ssh"
    cfg.KNOWN_HOSTS_PATH = data / "ssh" / "known_hosts"
    cfg.SSH_CONFIG_PATH = data / "ssh" / "ssh_config"
    cfg.HELP_DIR = tmp_path / "help"
    app = create_app(cfg)
    yield app, cfg, root, expected
    for job in scheduler.get_scheduler().get_jobs():
        if job.id.startswith("backup_task_"):
            job.remove()


def _runs(cfg, kind: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for run in get_task_history(cfg.DB_PATH, limit=1000):
        if run["kind"] == kind:
            counts[run["task"]] = counts.get(run["task"], 0) + 1
    return counts


def test_the_configuration_still_passes(upgraded):
    _app, cfg, _root, expected = upgraded
    assert config_errors(cfg.CONFIG_PATH.read_text()) == []
    tasks = ConfigFile(file_config=str(cfg.CONFIG_PATH)).read()["tasks"]
    assert [t["name"] for t in tasks] == expected["tasks"]


def test_the_schedule_still_runs(upgraded):
    app, _cfg, _root, expected = upgraded
    assert scheduler.load_task_schedules(app) == expected["schedules"]


def test_setup_is_still_finished(upgraded):
    app, *_ = upgraded
    assert get_setup_status(app)["complete"]


def test_the_run_history_is_still_there(upgraded):
    _app, cfg, _root, expected = upgraded
    assert _runs(cfg, "backup") == expected["task_runs"]
    assert _runs(cfg, "restore") == expected["restores"]
    assert _runs(cfg, "check") == expected["checks"]
    # What a release before it did not leave is not in its data
    assert _runs(cfg, "trial") == {
        task or "The copy of the settings": n for task, n in expected.get("trials", {}).items()}
    failed: dict[str, int] = {}
    for run in get_task_history(cfg.DB_PATH, limit=1000):
        if run["kind"] == "backup" and not run["success"]:
            failed[run["task"]] = failed.get(run["task"], 0) + 1
    assert failed == expected["failed_runs"]
    with LogDB(str(cfg.DB_PATH)) as log_db:
        assert [m["task"] for m in log_db.missed_runs()] == ["documents"]


def test_the_trials_still_say_how_they_went(upgraded):
    _app, cfg, _root, expected = upgraded
    with LogDB(str(cfg.DB_PATH)) as log_db:
        latest = log_db.trials.latest()
    assert set(latest) == set(expected.get("trials", {}))
    for task, trial in latest.items():
        assert trial["success"] and trial["completed"], (task, trial["message"])


def test_the_pins_still_show(upgraded):
    app, _cfg, root, expected = upgraded
    for task, pinned in expected.get("pins", {}).items():
        assert pins.read(root / "store" / task) == pinned
        page = app.test_client().get(f"/snapshots/{task}/").get_data(as_text=True)
        assert all(note in page for note in pinned.values())


def test_the_copy_of_the_settings_is_still_chosen(upgraded):
    app, cfg, _root, expected = upgraded
    kept = settings_copy.load(cfg.DATA_ROOT)
    assert bool(kept) is expected.get("settings_copy", False)
    page = app.test_client().get("/transfer/").get_data(as_text=True)
    if kept:
        assert kept.made and kept.error is None
        assert kept.name in page, "the file to look for on the day the server is lost"


def test_the_history_of_the_configuration_is_still_there(upgraded):
    _app, cfg, _root, expected = upgraded
    assert len(versions(cfg.CONFIG_PATH)) == expected["config_versions"]


def test_the_keys_still_go_to_their_hosts(upgraded):
    _app, cfg, _root, expected = upgraded
    assert key_hosts.load(cfg.SSH_KEY_DIR) == expected["keys"]
    key_hosts.write_ssh_config(cfg.SSH_KEY_DIR)
    ssh_config = cfg.SSH_CONFIG_PATH.read_text()
    for name, hosts in expected["keys"].items():
        for host in hosts:
            assert f"Host {host}\n    IdentityFile {cfg.SSH_KEY_DIR / name}\n" in ssh_config
    trusted = [line.split()[0] for line in cfg.KNOWN_HOSTS_PATH.read_text().splitlines()]
    assert trusted == expected["trusted_hosts"]


@pytest.mark.parametrize("page", [
    "/dashboard/", "/activity/", "/snapshots/", "/schedule/", "/general/", "/tasks/",
    "/config/", "/config/history/", "/machines/", "/transfer/",
])
def test_every_page_still_opens(upgraded, page):
    app, *_ = upgraded
    response = app.test_client().get(page)
    assert response.status_code == 200, page


def test_the_snapshots_of_the_release_still_show(upgraded):
    app, _cfg, _root, expected = upgraded
    client = app.test_client()
    for task, snapshots in expected["snapshots"].items():
        page = client.get(f"/snapshots/{task}/").get_data(as_text=True)
        for snapshot in snapshots:
            assert snapshot in page


@needs_rsync
def test_every_task_still_runs(upgraded, monkeypatch):
    _app, cfg, root, expected = upgraded
    monkeypatch.chdir(root)  # the engine writes its log.json in the current folder
    monkeypatch.setattr(engine, "get_config", lambda: cfg)
    # As a user who kept backing up: no gap of more than a year up to today
    for task in expected["tasks"]:
        day = date.fromisoformat(expected["snapshots"][task][-1]) + timedelta(days=300)
        while day < date.today():
            (root / "store" / task / day.isoformat()).mkdir()
            day += timedelta(days=300)
    before = settings_copy.load(cfg.DATA_ROOT)
    sent = []
    monkeypatch.setattr(engine, "send_message", lambda *a, **k: sent.append(a) or True,
                        raising=False)

    engine.main(file_config=str(cfg.CONFIG_PATH), mail_settings={})

    history = get_task_history(cfg.DB_PATH, limit=1000)
    for task in expected["tasks"]:
        newest = next(r for r in history if r["task"] == task and r["kind"] == "backup")
        assert newest["success"], (task, newest["steps"])
        assert [s["step"] for s in newest["steps"]][:3] == ["backup", "retention", "sync"]
        # The snapshots of the release are still there, next to the new one
        for snapshot in expected["snapshots"][task]:
            assert (root / "store" / task / snapshot).is_dir()
        assert (root / "remote" / task).is_dir()
    for store in ("store", "remote"):
        assert (root / store / ".mnemosynce-store").is_file()
        # What was pinned still is, in both stores
        for task, pinned in expected.get("pins", {}).items():
            assert pins.read(root / store / task) == pinned
            assert all((root / store / task / snapshot).is_dir() for snapshot in pinned)
    # The copy of the settings was made again, with the key that was there
    if before:
        kept = settings_copy.load(cfg.DATA_ROOT)
        assert (kept.key, kept.name, kept.error) == (before.key, before.name, None)
        assert kept.made > before.made
        assert export_file.decrypt((root / "remote" / kept.name).read_bytes(), kept.key,
                                   app_version()), "it opens"
    assert _runs(cfg, "backup") == {t: n + 1 for t, n in expected["task_runs"].items()}
    assert not sent
