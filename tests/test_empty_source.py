"""A source without files, such as a drive that is not mounted: no snapshot is made of it, and
the ones there are stay, until the source has files again or is accepted as it is."""
import shutil
import sqlite3
from datetime import date

import pytest
import yaml

from backup_server import main as engine
from backup_server.database import LogDB
from config.config import TestConfig

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")
TASK = "empty-source"


class Server:
    def __init__(self, root, monkeypatch, name=TASK, **task):
        self.root, self.source, self.name = root, root / "disk", name
        self.source.mkdir()
        self.fill()
        self.config = root / "backup_config.yml"
        self.config.write_text(yaml.dump({
            "dir_backup_local": str(root / "local"), "dir_backup_remote": str(root / "remote"),
            "tasks": [{"name": name, "dir_source": str(self.source), **task}]}))
        cfg = TestConfig()
        cfg.DATA_ROOT, cfg.DB_PATH = root, root / "log.db"
        cfg.SSH_CONFIG_PATH = root / "ssh_config"
        self.db_path = cfg.DB_PATH
        monkeypatch.setattr(engine, "get_config", lambda: cfg)
        monkeypatch.chdir(root)

    def fill(self):
        (self.source / "file.txt").write_text("text")

    def empty(self):
        shutil.rmtree(self.source)
        self.source.mkdir()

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

    def snapshot(self, store="local", day=None):
        return self.root / store / self.name / (day or date.today().isoformat())

    def files(self, store="local", day=None) -> list[str]:
        folder = self.snapshot(store, day)
        return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if not p.is_dir())


@pytest.fixture
def server(tmp_path, monkeypatch):
    return Server(tmp_path, monkeypatch)


def _succeeded(run) -> bool:
    return all(ok for ok, _reason in run.values())


@needs_rsync
def test_the_snapshot_of_the_day_stays_when_the_source_is_empty(server):
    assert _succeeded(server.run())
    server.empty()

    run = server.run()
    ok, reason = run["backup"]
    assert not ok and "its drive may not be mounted" in reason
    assert not run["retention"][0] and not run["sync"][0]
    assert server.files("local") == server.files("remote") == ["file.txt"]
    assert not list((server.root / "local" / TASK).glob(".in-progress-*"))
    with server.db() as db:
        since = db.empty_source(TASK, str(server.source))["dt_empty"]
    assert since
    assert not _succeeded(server.run())
    with server.db() as db:
        assert db.empty_source(TASK, str(server.source) + "/")["dt_empty"] == since

    server.fill()
    assert _succeeded(server.run())
    with server.db() as db:
        assert db.empty_source(TASK, str(server.source))["dt_empty"] is None


@needs_rsync
def test_a_snapshot_of_an_earlier_day_counts_too(server):
    server.run()
    server.snapshot().rename(server.snapshot(day="2026-01-01"))
    server.empty()
    assert not server.run()["backup"][0]
    assert not server.snapshot().exists()
    assert server.files(day="2026-01-01") == ["file.txt"]


@needs_rsync
def test_folders_alone_are_no_files(server):
    """The mount points of several drives in one source."""
    server.run()
    server.empty()
    (server.source / "disk1").mkdir()
    (server.source / "disk2").mkdir()
    assert not server.run()["backup"][0]


@needs_rsync
def test_a_source_emptied_on_purpose_is_backed_up_once_accepted(server):
    server.run()
    server.empty()
    server.run()
    with server.db() as db:
        db.accept_source(TASK, str(server.source))
    assert _succeeded(server.run())
    assert server.files("local") == server.files("remote") == []
    assert _succeeded(server.run()), "the newest snapshot has no files either now"
    # Accepted once: when files came and went, it is noticed again
    server.fill()
    assert _succeeded(server.run())
    server.empty()
    assert not _succeeded(server.run())


@needs_rsync
def test_a_source_that_never_had_files_is_backed_up(server):
    server.empty()
    assert _succeeded(server.run())
    assert _succeeded(server.run())


@needs_rsync
def test_a_link_is_a_file(server):
    server.run()
    server.empty()
    (server.source / "link").symlink_to("nowhere")
    assert _succeeded(server.run())


@needs_rsync
@pytest.mark.parametrize("to", ["dumps/", "[a]*?/app.db"])
def test_the_dump_under_a_mount_point_is_no_file_of_the_source(tmp_path, monkeypatch, to):
    """The dump is made in the source just before the backup, also when its drive is gone."""
    with sqlite3.connect(tmp_path / "app.db") as db:
        db.execute("CREATE TABLE t (a)")
    server = Server(tmp_path, monkeypatch, name="empty-source-dump",
                    before_backup={"sqlite": {"file": str(tmp_path / "app.db"), "to": to}})
    assert _succeeded(server.run())
    dump = f"{to.split('/')[0]}/app.db"
    assert server.files() == [dump, "file.txt"] or server.files() == ["file.txt", dump]
    server.empty()
    assert not server.run()["backup"][0]
    assert "file.txt" in server.files()


@needs_rsync
def test_a_source_of_only_the_dump_is_backed_up(tmp_path, monkeypatch):
    with sqlite3.connect(tmp_path / "app.db") as db:
        db.execute("CREATE TABLE t (a)")
    server = Server(tmp_path, monkeypatch, name="empty-source-only-dump",
                    before_backup={"sqlite": {"file": str(tmp_path / "app.db")}})
    server.empty()
    assert _succeeded(server.run())
    assert _succeeded(server.run())
    assert server.files() == ["dumps/app.db"]


# --- the dashboard ----------------------------------------------------------------


@pytest.fixture
def empty(app):
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": "/mnt/local", "dir_backup_remote": "me@nas:/store",
        "tasks": [{"name": "photos", "dir_source": "/mnt/photos"},
                  {"name": "docs", "dir_source": "/srv/docs"},
                  {"name": "moved", "dir_source": "/srv/new"}]}))
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.miss_source("photos", "/mnt/photos")
        db.miss_source("moved", "/srv/old")
        db.miss_source("gone", "/srv/gone")
    return app


def _known(app, task, source):
    with LogDB(str(app.config["DB_PATH"])) as db:
        return db.empty_source(task, source)


def test_the_dashboard_warns_and_one_click_accepts(empty, client):
    html = client.get("/dashboard/").get_data(as_text=True)
    assert "Is the drive of the source of photos mounted?" in html
    assert html.count('id="source-empty-') == 1, "only a source of the configuration"

    page = client.post("/dashboard/source/accept",
                       data={"task": "photos", "source": "/mnt/photos"},
                       follow_redirects=True).get_data(as_text=True)
    assert "The next backup of photos makes a snapshot" in page
    assert "source-empty-" not in page
    assert _known(empty, "photos", "/mnt/photos")["accepted"]


@pytest.mark.parametrize("task, source", [
    ("docs", "/srv/docs"), ("moved", "/srv/new"), ("moved", "/srv/old"),
    ("gone", "/srv/gone"), ("photos", "/other"), ("", "")])
def test_only_an_empty_source_of_the_configuration_is_accepted(empty, client, task, source):
    client.post("/dashboard/source/accept", data={"task": task, "source": source})
    assert not _known(empty, task, source)["accepted"]
    assert _known(empty, "photos", "/mnt/photos")["dt_empty"]
