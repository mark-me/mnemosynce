"""Leaving out or keeping a large file: which ones are a question, the pattern that leaves out one
file only, ``keep_large_files`` in the configuration, and what the form and the Tasks page get.

``test_large_files.py`` has how they are found, and ``test_look_in_browser.py`` the buttons.
"""

import re
import shutil

import pytest
import yaml

from backup_server.backup_task import BackupTask
from backup_server.config_file import task_errors
from backup_server.database import LogDB
from backup_server.dumps import rsync_literal
from backup_server.large_file_choices import ask_about_changing, ask_about_disks, to_leave_out
from backup_server.large_files import ChangingFile
from backup_server.look import Look
from backup_server.virtual_disks import VirtualDisk
from web import found_in_source

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")

GB = 10**9
NAMES = ["a b.img", "a*b", "a?b", "a[b]c", "a]b", "a\\b", "a\\*b", "[x\\]", "#x", "- y", "'\"$c",
         "é.img", "{a,b}", "a**", "!z", "axb", "ab", "end ", " start", "vm/deep.img", "deep.img"]


# --- the pattern --------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_only_that_file_is_left_out(tmp_path, name):
    """A whole backup: each of the others is in it, also in a folder with the same names."""
    source = tmp_path / "source"
    for place in ("", "again/"):
        for other in NAMES:
            (source / place / other).parent.mkdir(parents=True, exist_ok=True)
            (source / place / other).write_text("x")
    work = tmp_path / "local" / "t"
    work.mkdir(parents=True)
    # As a line of the form gives it
    status = BackupTask({"name": "t", "dir_source": str(source),
                         "excludes": [to_leave_out(name).strip()]},
                        str(tmp_path / "local"), str(tmp_path / "remote"), work_dir=work).start()
    assert status["success"], status["steps"]
    [snapshot] = [folder for folder in work.iterdir() if folder.is_dir()]
    there = {str(path.relative_to(snapshot)) for path in snapshot.rglob("*") if path.is_file()}
    assert there == {place + other for place in ("", "again/") for other in NAMES} - {name}


def test_without_a_wildcard_nothing_is_escaped():
    assert rsync_literal("a]b\\c") == "a]b\\c" and rsync_literal("a[b]") == "a\\[b\\]"


# --- which are a question -----------------------------------------------------------


def _changing(*paths) -> list[ChangingFile]:
    return [ChangingFile(path, 60 * GB, 6, 7, 410 * GB) for path in paths]


@pytest.fixture()
def snapshot(tmp_path):
    for path in ("vm/a.qcow2", "vm/b [1].img", "dumps/shop.dump", "db/PG_VERSION",
                 "db/global/pg_control", "db/base/1/2", "app.db", "redis/dump.rdb", "redis/x.img"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(b"SQLite format 3\x00" if path == "app.db" else b"x")
    return tmp_path


@pytest.mark.parametrize("task, asked", [
    ({}, ["vm/a.qcow2", "vm/b [1].img"]),
    ({"excludes": ["*.qcow2"]}, ["vm/b [1].img"]),
    ({"excludes": "/vm/"}, []),
    ({"excludes": ["/vm/b \\[1\\].img", "a.qcow"]}, ["vm/a.qcow2"]),
    ({"keep_large_files": ["vm/a.qcow2"]}, ["vm/b [1].img"]),
    ({"keep_large_files": "vm/b [1].img"}, ["vm/a.qcow2"]),
    ({"keep_large_files": ["a.qcow2", "/vm/"]}, ["vm/a.qcow2", "vm/b [1].img"]),
    ({"before_backup": "qemu-img convert /x /srv/vm/a.qcow2"}, ["vm/b [1].img"]),
    ({"before_backup": "echo aa.qcow2"}, ["vm/a.qcow2", "vm/b [1].img"]),
    ({"before_backup": [{"postgres": {}}, None, 3]}, ["vm/a.qcow2", "vm/b [1].img"]),
])
def test_which_files_are_a_question(snapshot, task, asked):
    task = {"name": "x", "dir_source": "me@pc:/srv", **task}
    found = ask_about_changing(task, _changing("vm/a.qcow2", "vm/b [1].img"), snapshot)
    assert [one.path for one in found] == asked


def test_a_dump_and_a_database_are_none(snapshot):
    task = {"name": "x", "dir_source": "me@pc:/srv/", "before_backup": [
        {"postgres": {"container": "c", "database": "shop", "to": "dumps/"}}]}
    files = _changing("dumps/shop.dump", "db/base/1/2", "app.db", "redis/dump.rdb", "redis/x.img",
                      "gone.img")
    assert [one.path for one in ask_about_changing(task, files, snapshot)] == ["redis/x.img"]
    disks = [VirtualDisk("dumps/shop.dump", GB), VirtualDisk("a.vdi", GB), VirtualDisk("b", GB)]
    assert ask_about_disks({**task, "keep_large_files": ["b"]}, disks) == [disks[1]]


@pytest.mark.parametrize("value, right", [
    (None, True), ([], True), (["a", "b c"], True), ("a", True), ([None], False),
    ([3], False), ([{"a": 1}], False), ({"a": 1}, False)])
def test_what_the_configuration_takes(app, value, right):
    from web.messages import stored
    errors = task_errors({}, {"name": "x", "dir_source": "/x", "keep_large_files": value})
    assert (errors == []) == right and all("keep_large_files" in error for error in errors)
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        assert all("keep_large_files" in stored(error) != error for error in errors)


# --- the pages ----------------------------------------------------------------------


@pytest.fixture()
def vms(app, tmp_path, monkeypatch):
    """The task vms, whose snapshots have a file that changes, and a source that is off."""
    data, names = app.config["DATA_ROOT"], ["2026-12-24", "2026-12-25", "2026-12-26"]
    for name in names:
        (data / "store/vms" / name / "vm").mkdir(parents=True)
        (data / "store/vms" / name / "vm/a b.qcow2").touch()
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(data / "store"), "dir_backup_remote": "a@nas:/r",
        "tasks": [{"name": "vms", "dir_source": "me@pc:/srv", "stale_after_days": 3}]}))
    with LogDB(app.config["DB_PATH"]) as db, db.db:
        db._insert_space("vms", {
            "dt_counted": 1.0, "used": 1, "full_copies": 1, "snapshots": [],
            "changing": [vars(one) for one in _changing("vm/a b.qcow2")]})
    monkeypatch.setattr(found_in_source, "look",
                        lambda *_: Look([], error="no answer within 7 seconds"))
    return app.config["CONFIG_PATH"]


FORM = {"old_name": "vms", "name": "vms", "source_kind": "remote", "source_login": "me@pc",
        "source_path": "/srv", "before_kind": "none", "schedule_kind": "global",
        "stale_after_days": "3"}


def test_the_snapshots_say_it_also_when_the_machine_is_off(client, vms):
    [one] = client.post("/tasks/known", data=FORM).json["found"]
    assert one["title"] == "vm/a b.qcow2 is kept again and again" and one["kind"] == "large"
    for words in ("takes 60 GB", "6 of the last 7", "410 GB on the local store",
                  "no backup of this file"):
        assert words in one["text"]
    leave, keep = one["actions"]
    assert leave["excludes"] == ["/vm/a b.qcow2"] and keep["keep"] == ["vm/a b.qcow2"]
    assert one["link"].endswith("user/large-files/#what-you-can-do")
    for url, data in (("/tasks/look", FORM), ("/tasks/vms/look", {})):
        result = client.post(url, data=data).json
        assert result["found"] == [one] and result["failed"] and "no answer" in result["says"]


@pytest.mark.parametrize("change", [
    {"old_name": ""}, {"source_path": "/other"}, {"excludes": "*.qcow2"},
    {"keep_large_files": "vm/a b.qcow2"}])
def test_when_it_is_not_asked(client, vms, change):
    assert client.post("/tasks/known", data={**FORM, **change}).json == {"found": []}


def test_the_disks_of_the_source_count_when_the_snapshots_say_nothing(client, vms, monkeypatch):
    monkeypatch.setattr(found_in_source, "look",
                        lambda *_: Look([], disks=[VirtualDisk("w.vdi", 60 * GB)] * 12))
    [one] = client.post("/tasks/look", data=FORM).json["found"]
    assert "kept again" in one["title"], "there are three snapshots"
    result = client.post("/tasks/look", data={**FORM, "old_name": ""}).json
    assert len(result["found"]) == 10 and result["more"] == "And 2 more."
    assert result["found"][0]["title"] == "w.vdi is a virtual disk"
    assert "420 GB in a week" in result["found"][0]["text"]


def test_keeping_is_saved_with_the_task_and_taken_back(client, vms):
    before = vms.read_text()
    assert "Large files to keep" in client.get("/tasks/vms/edit").text
    client.post("/tasks/save", data={**FORM, "keep_large_files": "vm/a b.qcow2\n\n"})
    assert yaml.safe_load(vms.read_text())["tasks"][0]["keep_large_files"] == ["vm/a b.qcow2"]
    page = client.get("/tasks/vms/edit").text
    assert ">vm/a b.qcow2</textarea>" in page and 'id="keep-row">' in page
    assert client.post("/tasks/vms/look").json["found"] == []
    client.post("/tasks/save", data=FORM)
    assert vms.read_text() == before
    assert 'id="keep-row" hidden>' in client.get("/tasks/vms/edit").text


def _row(page: str) -> str:
    """The rows of the large files on the space page, as text."""
    _, _, card = page.partition('id="large-files"')
    return " ".join(re.sub(r"<[^>]+>", " ", card.partition("</section>")[0]).split())


def test_the_space_page_names_it_and_leads_to_the_task(client, vms):
    page = client.get("/dashboard/space/vms").text
    assert "vm/a b.qcow2 60 GB 6 of the last 7 snapshots 410 GB Not decided yet" in _row(page)
    assert 'href="/tasks/vms/edit">Decide in the task</a>' in page
    assert 'id="large-files"' not in client.get("/dashboard/space/vms?store=remote").text


@pytest.mark.parametrize("change, says", [
    ({"keep_large_files": "vm/a b.qcow2"}, "You keep it"), ({"excludes": "*.qcow2"}, "—")])
def test_the_space_page_still_names_what_is_decided(client, vms, change, says):
    client.post("/tasks/save", data={**FORM, **change})
    page = client.get("/dashboard/space/vms").text
    assert f"410 GB {says} " in _row(page) and "Decide in the task" not in page


def test_the_space_page_of_a_task_that_is_gone_or_has_no_large_file(client, app, vms):
    config = yaml.safe_load(vms.read_text())
    vms.write_text(yaml.dump({**config, "tasks": [{**config["tasks"][0], "name": "other"}]}))
    page = client.get("/dashboard/space/vms").text
    assert "vm/a b.qcow2" in _row(page) and "Decide in the task" not in page
    assert 'id="large-files"' not in client.get("/dashboard/space/other").text


def test_the_space_page_shows_ten_and_says_how_many_more(client, app, vms):
    with LogDB(app.config["DB_PATH"]) as db, db.db:
        db._insert_space("vms", {
            "dt_counted": 2.0, "used": 1, "full_copies": 1, "snapshots": [],
            "changing": [vars(one) for one in _changing(*(f"{n}.img" for n in range(12)))]})
    row = _row(client.get("/dashboard/space/vms").text)
    assert row.count(".img") == 10 and "And 2 more." in row
