"""A store on a drive that is not mounted: noticed by the file that is missing there, so no
backup goes to the system drive instead."""
import shutil
import sqlite3
import subprocess

import pytest
import yaml

from backup_server import main as engine
from backup_server.database import LOCAL, REMOTE, LogDB
from backup_server.store_marker import MARKER, open_store
from config.config import TestConfig

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")
DAY = "2026-12-01"


class Server:
    """A configuration with two folders as its stores, each on a drive of its own that can be
    taken away: ``unmount`` leaves the empty mount point, or nothing."""

    def __init__(self, root, monkeypatch):
        self.root = root
        self.local, self.remote = root / "disk1" / "local", root / "disk2" / "remote"
        self.config = root / "backup_config.yml"
        (root / "docs").mkdir()
        (root / "docs" / "file.txt").write_text("text")
        self.config.write_text(yaml.dump({
            "dir_backup_local": str(self.local), "dir_backup_remote": str(self.remote),
            "tasks": [{"name": "store-marker", "dir_source": str(root / "docs")}]}))
        cfg = TestConfig()
        cfg.DATA_ROOT, cfg.DB_PATH = root, root / "log.db"
        cfg.SSH_CONFIG_PATH = root / "ssh_config"
        self.db_path = cfg.DB_PATH
        monkeypatch.setattr(engine, "get_config", lambda: cfg)
        monkeypatch.chdir(root)

    def db(self) -> LogDB:
        return LogDB(str(self.db_path))

    def run(self) -> dict[str, tuple[bool, str | None]]:
        """Run the task; per step whether it succeeded, and why not."""
        engine.main(str(self.config), mail_settings={})
        with sqlite3.connect(self.db_path) as db:
            rows = db.execute(
                """SELECT id_step, success_step, skip_reason FROM task_run
                   WHERE dt_task_start = (SELECT MAX(dt_task_start) FROM task_run)""").fetchall()
        return {step: (bool(success), reason) for step, success, reason in rows}

    def unmount(self, store, leave_mount_point: bool):
        disk = store.parent
        disk.rename(self.root / f"{disk.name}-away")
        if leave_mount_point:
            disk.mkdir()

    def mount(self, store):
        shutil.rmtree(store.parent, ignore_errors=True)
        (self.root / f"{store.parent.name}-away").rename(store.parent)


@pytest.fixture
def server(tmp_path, monkeypatch):
    return Server(tmp_path, monkeypatch)


def _succeeded(run) -> bool:
    return all(ok for ok, _reason in run.values())


@needs_rsync
def test_a_first_backup_leaves_the_file_in_both_stores(server):
    assert _succeeded(server.run())
    assert "backup store" in (server.local / MARKER).read_text()
    assert (server.remote / MARKER).is_file()
    assert _succeeded(server.run())


@needs_rsync
@pytest.mark.parametrize("leave_mount_point", [True, False])
def test_a_local_drive_that_is_not_mounted(server, leave_mount_point):
    server.run()
    server.unmount(server.local, leave_mount_point)

    run = server.run()
    ok, reason = run["backup"]
    assert not ok and "its drive may not be mounted" in reason
    assert not run["sync"][0]
    assert not server.local.exists(), "nothing was written to the system drive"
    assert server.local.parent.exists() is leave_mount_point

    server.mount(server.local)
    assert _succeeded(server.run())
    with server.db() as db:
        assert db.store_marker(str(server.local))["dt_missing"] is None


@needs_rsync
@pytest.mark.parametrize("leave_mount_point", [True, False])
def test_a_remote_drive_that_is_not_mounted(server, leave_mount_point):
    """The local backup is made all the same; the sync fails."""
    server.run()
    server.unmount(server.remote, leave_mount_point)

    run = server.run()
    assert run["backup"][0]
    ok, reason = run["sync"]
    assert not ok and reason.startswith(f"The remote store {server.remote} is not the one")
    assert not server.remote.exists()

    server.mount(server.remote)
    assert _succeeded(server.run())


@needs_rsync
def test_a_store_replaced_on_purpose_is_used_once_accepted(server):
    server.run()
    shutil.rmtree(server.local)
    assert not _succeeded(server.run())
    with server.db() as db:
        db.accept_store(str(server.local) + "/")
    assert _succeeded(server.run())
    assert (server.local / MARKER).is_file()
    # Accepted once: when this one goes, it is noticed again
    shutil.rmtree(server.local)
    assert not _succeeded(server.run())


@needs_rsync
def test_another_path_in_the_configuration_is_a_new_store(server):
    server.run()
    text = server.config.read_text().replace(str(server.local), str(server.root / "other"))
    server.config.write_text(text)
    assert _succeeded(server.run())


# --- stores from before there was such a file -------------------------------------


def _used_before(db: LogDB, which: str, store) -> None:
    step = {"step": "backup" if which == LOCAL else "sync", "success": True, "dt_start": 1,
            "dir_to": f"{store}/"}
    db.add_task_run({"name": "docs", "dt_task_start": 1, "success": True, "steps": [step]})


@pytest.mark.parametrize("which", [LOCAL, REMOTE])
def test_a_store_with_snapshots_gets_the_file(db, tmp_path, which):
    _used_before(db, which, tmp_path)
    (tmp_path / "docs" / DAY).mkdir(parents=True)
    assert open_store(db, which, str(tmp_path)) is None
    assert (tmp_path / MARKER).is_file()


@pytest.mark.parametrize("which", [LOCAL, REMOTE])
def test_an_empty_store_that_had_backups_is_refused(db, tmp_path, which):
    _used_before(db, which, tmp_path)
    reason = open_store(db, which, str(tmp_path))
    assert reason.startswith(f"The {which} store {tmp_path} is not the one used before")
    assert list(tmp_path.iterdir()) == []
    since = db.store_marker(str(tmp_path))["dt_missing"]
    assert open_store(db, which, str(tmp_path)) and \
        db.store_marker(str(tmp_path))["dt_missing"] == since
    # Mounted: its snapshots are there, and the file is not yet
    (tmp_path / "docs" / DAY).mkdir(parents=True)
    assert open_store(db, which, str(tmp_path)) is None


def test_snapshots_do_not_stand_in_for_a_file_that_was_there(db, tmp_path):
    """Under the mount point can be what an unnoticed backup left on the system drive."""
    open_store(db, LOCAL, str(tmp_path))
    (tmp_path / MARKER).unlink()
    (tmp_path / "docs" / DAY).mkdir(parents=True)
    assert open_store(db, LOCAL, str(tmp_path))


# --- what can go wrong ------------------------------------------------------------


def _shell(looked, marked=(0, "", "")):
    results = iter([looked, marked])

    def run(_script):
        code, out, err = next(results)
        return subprocess.CompletedProcess([], code, out, err)
    return run


def test_a_store_that_cannot_be_looked_at_is_not_used(db):
    reason = open_store(db, REMOTE, "me@nas:/store", _shell((255, "", "Connection closed\n")))
    assert reason == ("Could not look whether the remote store me@nas:/store is there: "
                      "Connection closed")
    assert db.store_marker("me@nas:/store")["dt_missing"] is None


def test_what_a_login_shell_says_first_is_skipped(db):
    shell = _shell((0, "Welcome to nas\nmarked\n", ""))
    assert open_store(db, REMOTE, "me@nas:/store", shell) is None
    assert db.store_marker("me@nas:/store")["marked"]


def test_a_store_where_the_file_cannot_be_written_is_still_used(db):
    """The user may write in the task folders alone: the backup goes on, and it is not
    remembered as a store with the file."""
    shell = _shell((0, "snapshots\n", ""), (1, "", "Permission denied"))
    assert open_store(db, REMOTE, "me@nas:/store", shell) is None
    assert not db.store_marker("me@nas:/store")["marked"]


def test_a_path_with_special_characters(db, tmp_path):
    store = tmp_path / "my $(touch x) 'store'"
    assert open_store(db, LOCAL, str(store)) is None
    assert (store / MARKER).is_file()


# --- the dashboard ----------------------------------------------------------------


@pytest.fixture
def refused(app):
    """The local store of the app is refused."""
    path = app.config["CONFIG_PATH"]
    config = yaml.safe_load(path.read_text())
    config |= {"dir_backup_local": "/mnt/disk/local", "dir_backup_remote": "me@nas:/store"}
    path.write_text(yaml.dump(config))
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.mark_store("/mnt/disk/local")
        db.miss_store("/mnt/disk/local")
        db.miss_store("/mnt/earlier")
    return app


def _marker(app, store):
    with LogDB(str(app.config["DB_PATH"])) as db:
        return db.store_marker(store)


def test_the_dashboard_warns_and_one_click_accepts(refused, client):
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'id="local-store-refused"' in html and 'id="remote-store-refused"' not in html
    assert "/mnt/earlier" not in html, "no store of the configuration any more"

    page = client.post("/dashboard/store/accept", data={"store": "/mnt/disk/local"},
                       follow_redirects=True).get_data(as_text=True)
    assert "The next backup uses /mnt/disk/local as it is." in page
    assert "local-store-refused" not in page
    assert _marker(refused, "/mnt/disk/local")["accepted"]


@pytest.mark.parametrize("store", ["/mnt/earlier", "me@nas:/store", "/etc", ""])
def test_only_a_refused_store_of_the_configuration_is_accepted(refused, client, store):
    client.post("/dashboard/store/accept", data={"store": store})
    assert not _marker(refused, store)["accepted"]
    assert _marker(refused, "/mnt/disk/local")["dt_missing"]
