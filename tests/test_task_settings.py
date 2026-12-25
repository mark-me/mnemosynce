"""Task settings that cannot work: one text for the excludes, a name that is no folder, and a
source with the store in it. A wrong one fails its own task; the others run."""
import os
import shutil
import sqlite3

import pytest
import yaml

from backup_server import locations
from backup_server import main as engine
from backup_server.config_file import task_errors
from backup_server.locations import own_snapshots, places, store_excludes
from backup_server.stop import StopSignal
from config.config import TestConfig
from web.routes.config_editor import _validate
from web.task_form import form_values

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run tasks on the folder ``srv``, which has the local store in it; returns the reason of
    each backup that failed, per task, and what was told."""
    for file in ("a.txt", "tmp/b.txt", "t/c.txt", "app/backups/d.txt"):
        (tmp_path / "srv" / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "srv" / file).write_text(file)
    cfg = TestConfig()
    cfg.DATA_ROOT, cfg.DB_PATH = tmp_path, tmp_path / "log.db"
    cfg.SSH_CONFIG_PATH = tmp_path / "ssh_config"
    monkeypatch.setattr(engine, "get_config", lambda: cfg)
    monkeypatch.chdir(tmp_path)
    told = []
    monkeypatch.setattr(engine, "notify", lambda _settings, note: told.append(note) or True)

    def start(*tasks, only=None, **settings) -> tuple[dict, list]:
        config = {"dir_backup_local": str(tmp_path / "srv" / "backups"),
                  "dir_backup_remote": str(tmp_path / "remote"),
                  "tasks": [{"dir_source": str(tmp_path / "srv"), **task} for task in tasks],
                  **settings}
        path = tmp_path / "backup_config.yml"
        path.write_text(yaml.dump(config))
        engine.main(str(path), mail_settings={}, task_name=only, stop=StopSignal())
        with sqlite3.connect(cfg.DB_PATH) as db:
            rows = db.execute("SELECT id_task, skip_reason, success_step FROM task_run "
                              "WHERE id_step = 'backup'").fetchall()
        return {task: None if ok else reason for task, reason, ok in rows}, told
    return start


def _files(store, task) -> set[str]:
    """The files in the newest snapshot of *task*."""
    snapshot = max(p for p in (store / task).iterdir() if p.is_dir() and p.name[:2] == "20")
    return {str(p.relative_to(snapshot)) for p in snapshot.rglob("*") if p.is_file()}


@needs_rsync
def test_excludes_as_one_text(run, tmp_path):
    assert run({"name": "settings-a", "excludes": "tmp"})[0] == {"settings-a": None}
    assert _files(tmp_path / "srv" / "backups", "settings-a") == {
        "a.txt", "t/c.txt", "app/backups/d.txt"}


@needs_rsync
def test_the_store_in_the_source_is_left_out(run, tmp_path):
    """Also by the second backup, and a folder of the same name elsewhere is kept."""
    everything = {"a.txt", "tmp/b.txt", "t/c.txt", "app/backups/d.txt"}
    for _ in range(2):
        run({"name": "settings-a"}, {"name": "settings-b"})
        assert _files(tmp_path / "srv" / "backups", "settings-a") == everything
        assert _files(tmp_path / "srv" / "backups", "settings-b") == everything


@needs_rsync
@pytest.mark.parametrize("wrong, reason", [
    ({"excludes": ["ok", 2024]}, "excludes has '2024', which is not text; put it in quotes."),
    ({"before_backup": ""}, "before_backup must be"),
    ({"stale_after_days": "x"}, "stale_after_days"),
    ({"sync_bandwidth_limit": "x"}, "sync_bandwidth_limit"),
    ({"dir_source": None}, "dir_source must be a folder"),
])
def test_a_wrong_setting_fails_its_own_task_only(run, wrong, reason):
    results, told = run({"name": "settings-a", **wrong}, {"name": "settings-b"})
    assert results["settings-b"] is None
    assert results["settings-a"].startswith("Task 'settings-a': ")
    assert reason in results["settings-a"]
    assert [note.title for note in told] == ["Backup failed: settings-a"]


@needs_rsync
def test_a_name_that_is_a_number_is_told_as_text(run):
    results, _told = run({"name": 2024}, {"name": "settings-b"}, only=[2024])
    assert results == {"2024": "Task '2024': name must be text; put it in quotes."}


def test_a_name_never_leaves_the_store(run, tmp_path):
    results, _told = run({"name": "../outside"})
    assert "without a slash" in results["../outside"]
    assert not (tmp_path / "srv" / "outside").exists()


@needs_rsync
@pytest.mark.parametrize("names", [("a", "a"), (1, 1), (1, "1"), ("None", "None")])
def test_tasks_of_one_name_fail_as_one_and_the_others_run(run, names):
    results, told = run({"name": names[0]}, {"name": "settings-b"}, {"name": names[1]})
    name = str(names[0])
    assert results == {name: f"Task '{name}': another task has the same name; give each a name "
                             "of its own.", "settings-b": None}
    assert [note.title for note in told] == [f"Backup failed: {name}"]


STORES = {"dir_backup_local": "/srv/backups", "dir_backup_remote": "me@nas:/volume/backups"}


@pytest.mark.parametrize("task", [
    {}, {"excludes": None}, {"excludes": []}, {"excludes": ""}, {"excludes": False},
    {"excludes": "*.log"}, {"excludes": ["a b", "*.log"]},
    {"name": "with space"}, {"name": "photo's"}, {"name": "..."}, {"name": "2024"},
    {"dir_source": "/srv"}, {"dir_source": "/"}, {"dir_source": "/srv/backups/other"},
    {"dir_source": "/srv/backups2"}, {"dir_source": "me@nas:/volume"},
    {"dir_source": "me@other:/volume/backups"}, {"dir_source": "me@nas:/srv/backups"},
])
def test_settings_that_work_are_accepted(task):
    assert task_errors(STORES, {"name": "docs", "dir_source": "/data", **task}) == []


@pytest.mark.parametrize("task, error", [
    ({"name": 5}, "in quotes"), ({"name": True}, "in quotes"), ({"name": None}, "in quotes"),
    ({"name": ""}, "name of a folder"), ({"name": " "}, "name of a folder"),
    ({"name": "a/b"}, "name of a folder"), ({"name": ".."}, "name of a folder"),
    ({"name": "."}, "name of a folder"),
    ({"excludes": 5}, "in quotes"), ({"excludes": [None]}, "empty item"),
    ({"excludes": {"a": 1}}, "must be a list"), ({"excludes": [["a"]]}, "must be a list"),
    ({"dir_source": 5}, "must be a folder"), ({"dir_source": ""}, "must be a folder"),
    ({"dir_source": "/srv/backups/"}, "where its snapshots go"),
    ({"dir_source": "/srv/backups/docs"}, "where its snapshots go"),
    ({"dir_source": "/srv/backups/docs/latest"}, "where its snapshots go"),
    ({"dir_source": "you@NAS:/volume/backups"}, "where its snapshots go"),
])
def test_settings_that_cannot_work_are_refused(task, error):
    """By the engine and by the editor, once each."""
    task = {"name": "docs", "dir_source": "/data", **task}
    errors = task_errors(STORES, task)
    assert len(errors) == 1 and error in errors[0]
    assert _validate(yaml.dump({**STORES, "tasks": [task]})) == errors


def test_the_form_shows_excludes_of_one_text():
    assert form_values({"name": "docs", "excludes": "*.log"})["excludes"] == "*.log"


def test_places(tmp_path):
    (tmp_path / "data" / "store").mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "data" / "store")
    assert places(str(tmp_path / "link"), str(tmp_path / "data")) == ["store"]
    assert places("/srv/a/b/", "/srv") == ["a/b"]
    assert places("/srv", "/srv/") == [""]
    assert places("/srv", "/srv/a") == []
    assert places("/srvs", "/srv") == []
    assert places("me@h:/a/b", "you@H:/a/") == ["b"]
    assert places("me@h:/a", "/a") == []


def _mounted(monkeypatch, tmp_path, *mounts):
    file = tmp_path / "mountinfo"
    file.write_text("".join(f"1 0 {disk} {root} {point} rw - ext4 /dev/x rw\n"
                            for disk, root, point in mounts))
    monkeypatch.setattr(locations, "MOUNTS", file)


def test_a_store_under_another_path(monkeypatch, tmp_path):
    """What is mounted where, as Linux tells it; the functional tests do it in Docker."""
    _mounted(monkeypatch, tmp_path, ("0:1", "/", "/"), ("8:1", "/srv", "/source"),
             ("8:1", r"/srv/my\040backups", "/backups"), ("8:2", "/", "/source/disk"),
             ("8:2", "/", "/disk"))
    monkeypatch.setattr(os.path, "samefile", lambda _a, _b: True)
    assert store_excludes("/source", ["/backups", "/disk/store"]) == [
        "/my backups/", "/disk/store/"]
    assert store_excludes("/source/a", ["/backups"]) == []
    assert own_snapshots("/backups", "docs", ["/backups"])


def test_a_folder_that_is_not_the_store_is_never_left_out(monkeypatch, tmp_path):
    """Such as one that another mount lies over, or that is not there."""
    source, store = tmp_path / "source", tmp_path / "store"
    (source / "backups").mkdir(parents=True)
    store.mkdir()
    for point in (source, tmp_path / "gone"):
        _mounted(monkeypatch, tmp_path, ("8:1", "/srv", point), ("8:1", "/srv/backups", store))
        assert places(str(store), str(point)) == []


@pytest.mark.parametrize("text", [None, "", "not a list of mounts\n"])
def test_a_system_that_does_not_list_its_mounts(monkeypatch, tmp_path, text):
    monkeypatch.setattr(locations, "MOUNTS", tmp_path / "mountinfo")
    if text is not None:
        (tmp_path / "mountinfo").write_text(text)
    assert store_excludes("/srv", ["/srv/x", "/y"]) == ["/x/"]


def test_store_excludes():
    assert store_excludes("/srv", ["/srv/back[1]", "me@nas:/srv/x"]) == [r"/back\[1\]/"]
    assert store_excludes("me@nas:/srv", ["/srv/x", "me@nas:/srv/x"]) == ["/x/"]
    assert store_excludes("/", ["/backups", ""]) == ["/backups/"]
    assert store_excludes("/srv/x", ["/srv/x", "/srv"]) == []
    assert not own_snapshots("/srv", "docs", ["", "/srv/x"])
