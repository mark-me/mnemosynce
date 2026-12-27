"""The databases and apps in the source, on the task form in a browser (#325): "Use this" with the
keyboard, what it fills in and what it leaves as it is, and looking again; and in the setup
wizard (#326), at the Tasks step and at the Machines step. "Look for databases and large files"
on the Tasks page (#327) looks in every task, also when a machine is off, and stops when asked.
And the choice about a large file (#381).

These run with the accessibility tests, which have Chromium, and are skipped or fail without it
as they do. What is found is real: SQLite files and a Vaultwarden folder on this machine.
"""

import os
import shutil
import sqlite3

import pytest
import yaml

from tests.test_accessibility import _axe
from tests.test_connections_in_browser import finished  # noqa: F401 (fixture)
from tests.test_first_setup import LOGIN, chromium, new_server  # noqa: F401 (fixtures)

pytestmark = [pytest.mark.accessibility,
              pytest.mark.skipif(not shutil.which("rsync"), reason="needs rsync")]


def _database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE t (a)")


@pytest.fixture
def form(new_server, chromium, finished, tmp_path, monkeypatch):  # noqa: F811
    # As in Mnemosynce's own container: a Docker that cannot be used
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/docker").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "bin/docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    base, data = new_server
    apps = data / "apps"
    _database(apps / "notes/notes.db")
    config = data / "backup_config.yml"
    config.write_text(f"dir_backup_local: {data}/local\ndir_backup_remote: {data}/remote\n"
                      f"tasks:\n  - name: Apps\n    dir_source: {apps}\n    excludes:\n"
                      "      - tmp   # not needed\n    before_backup: echo hi\n")
    page = chromium.new_context(base_url=base, locale="en-GB",
                                reduced_motion="reduce").new_page()
    page.set_default_timeout(15_000)
    problems = []
    page.on("pageerror", lambda exc: problems.append(str(exc)))
    page.goto("/login")
    page.fill("input[name=username]", LOGIN[0])
    page.fill("input[name=password]", LOGIN[1])
    page.click("main button[type=submit]")
    page.wait_for_url(lambda url: "/login" not in url)
    page.goto("/tasks/Apps/edit")
    yield page, apps, config
    assert problems == []


@pytest.fixture
def wizard(new_server, chromium):  # noqa: F811
    """Logged in with the stores filled in, on a phone; an error in a script fails the test."""
    base, data = new_server
    page = chromium.new_context(base_url=base, locale="en-GB", reduced_motion="reduce",
                                viewport={"width": 390, "height": 800}).new_page()
    page.set_default_timeout(15_000)
    problems = []
    page.on("pageerror", lambda exc: problems.append(str(exc)))

    def start(remote, tasks="[]"):
        config = data / "backup_config.yml"
        config.write_text(f"dir_backup_local: {data}/local\ndir_backup_remote: {remote}\n"
                          f"tasks: {tasks}\n")
        page.goto("/login")
        page.fill("input[name=username]", LOGIN[0])
        page.fill("input[name=password]", LOGIN[1])
        page.click("main button[type=submit]")
        page.wait_for_url(lambda url: "/login" not in url)
        return page, data, config

    yield start
    assert problems == []


def _wait(page, text):
    page.wait_for_selector(f"#found-in-source [data-status]:has-text('{text}')")


def test_use_this_adds_to_what_is_there(form):
    page, apps, config = form
    before = config.read_text()
    _wait(page, "Found 1 database or app in the source.")
    assert _axe(page) == []
    page.focus("#found-in-source [data-found] button")
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "before-dump-2"
    assert page.input_value("#dump-file-2") == str(apps / "notes/notes.db")
    assert page.input_value("#before-text") == "echo hi", "what was there stays"
    assert "Filled in below" in page.inner_text("[data-found]")
    assert _axe(page) == []
    assert config.read_text() == before, "nothing is saved by itself"

    page.click("#task-form button[type=submit]")
    page.wait_for_url("**/tasks/")
    task = yaml.safe_load(config.read_text())["tasks"][0]
    assert task["before_backup"] == ["echo hi", {"sqlite": {"file": str(apps / "notes/notes.db")}}]
    assert "- tmp   # not needed" in config.read_text()
    page.goto("/tasks/Apps/edit")
    _wait(page, "No database, app or large changing file found that needs something.")


def test_it_looks_again_when_the_source_changes(form):
    page, apps, _config = form
    _wait(page, "Found 1")
    _database(apps / "vault/db.sqlite3")
    (apps / "vault/rsa_key.pem").touch()
    page.focus("[data-look-again]")
    page.keyboard.press("Enter")
    _wait(page, "Found 2")
    assert "login on this same server" in page.inner_text("[data-found]"), "without Docker"
    page.fill("#source-path", str(apps / "nothing"))
    page.keyboard.press("Tab")
    _wait(page, "Could not look in the source")
    page.fill("#source-path", "")
    page.keyboard.press("Tab")
    page.wait_for_selector("#found-in-source", state="hidden")


def test_a_task_is_saved_while_it_still_looks(form):
    page, _apps, _config = form
    page.route("**/tasks/look", lambda route: None)
    page.goto("/tasks/Apps/edit")
    _wait(page, "Looking for databases and large files in the source")
    page.click("#task-form button[type=submit]")
    page.wait_for_url("**/tasks/")


def test_the_tasks_step_of_the_wizard(wizard, tmp_path):
    page, data, config = wizard(tmp_path / "remote")
    (data / "photos").mkdir()
    _database(data / "apps/notes.db")
    page.goto("/setup/tasks")
    page.fill("#name", "Apps")
    with page.expect_response("**/setup/tasks/look"):
        page.fill("#source-path", str(data / "photos"))
        page.keyboard.press("Tab")
    page.wait_for_selector("#found-in-source", state="hidden")
    assert not page.is_visible("#before-blocks"), "without a database the step is as it was"

    page.fill("#source-path", str(data / "apps"))
    page.keyboard.press("Tab")
    _wait(page, "Found 1 database or app in the source.")
    page.focus("[data-found] button")
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "before-dump"
    assert page.input_value("#dump-file") == str(data / "apps/notes.db")
    assert _axe(page) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#task-form button[type=submit]")
    page.wait_for_selector("#task-list")
    assert yaml.safe_load(config.read_text())["tasks"] == [
        {"name": "Apps", "dir_source": str(data / "apps"),
         "before_backup": {"sqlite": {"file": str(data / "apps/notes.db")}}}]


def test_the_machines_step_of_the_wizard(wizard, pc):
    (pc.home / "store").mkdir()
    (pc.home / "photos").mkdir()
    _database(pc.home / "apps/notes.db")
    page, _data, config = wizard(f"me@pc:{pc.home}/store", f"""
  - name: photos
    dir_source: me@pc:{pc.home}/photos
  - name: apps
    dir_source: me@pc:{pc.home}/apps""")
    page.goto("/setup/machines")
    assert not page.is_visible("[data-tasks]")
    page.click("[data-action=test]")
    link = page.wait_for_selector("[data-tasks] a")
    page.wait_for_function("!document.querySelector('[data-tasks]').textContent.includes('Looking')")
    text = page.inner_text("[data-tasks]")
    assert "SQLite in notes.db" in text and "photos" not in text
    assert "SQLite in notes.db" in page.text_content("#announcer")
    assert _axe(page) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    link.focus()
    page.keyboard.press("Enter")
    page.wait_for_url("**/setup/tasks/apps/edit**")
    page.click("[data-found] button")
    with page.expect_response("**/setup/tasks/photos/look"), \
            page.expect_response("**/setup/tasks/apps/look") as last:
        page.click("#task-form button[type=submit]")
        page.wait_for_url("**/setup/machines")
    assert last.value.json() is None, "it is arranged now"
    page.wait_for_selector("[data-tasks]", state="hidden")
    task = yaml.safe_load(config.read_text())["tasks"][1]
    assert task["before_backup"] == {"sqlite": {"file": f"{pc.home}/apps/notes.db"}}


@pytest.fixture
def tasks_page(form, pc):
    """The Tasks page with a database, a folder without one, and a machine that is off."""
    page, apps, config = form
    _wait(page, "Found 1")          # else its form still looks when the page goes away
    (apps.parent / "photos").mkdir()
    pc.set(on=False)
    config.write_text(f"""dir_backup_local: {apps.parent}/local
dir_backup_remote: {apps.parent}/remote
tasks:
  - name: Laptop
    dir_source: me@pc:{pc.home}
  - name: Photos
    dir_source: {apps.parent}/photos
  - name: Apps
    dir_source: {apps}
""")
    asked = []
    page.on("request", lambda request: request.url.endswith("/look") and asked.append(
        request.url.split("/")[-2]))
    page.goto("/tasks/")
    return page, asked


def test_the_tasks_page_looks_in_every_task(tasks_page):
    page, asked = tasks_page
    page.set_viewport_size({"width": 390, "height": 800})
    assert asked == [] and not page.is_visible("#look-result"), "only after a click"
    page.focus("#look-start")
    page.keyboard.press("Enter")
    page.wait_for_selector("#look-status:has-text('Done.')")
    assert asked == ["Laptop", "Photos", "Apps"], "one after the other, also past the first"
    assert page.inner_text("#look-status") \
        == "Done. Found something in 1 task. Could not look in 1 task."
    assert page.text_content("#announcer") == page.inner_text("#look-status")
    laptop, photos, apps = page.locator("#look-list li.list-group-item").all_inner_texts()
    assert "me@pc" in laptop and "Could not look" in laptop
    assert "No database, app or large changing file found" in photos
    assert "SQLite in notes/notes.db" in apps
    assert page.evaluate("document.activeElement.id") == "look-start"
    assert _axe(page) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#look-list a")
    page.wait_for_url("**/tasks/Apps/edit")
    _wait(page, "Found 1")


def test_looking_in_every_task_can_be_stopped(tasks_page):
    page, asked = tasks_page
    page.route("**/tasks/Photos/look", lambda route: None)
    page.click("#look-start")
    page.wait_for_selector("#look-status:has-text('Looking in Photos, task 2 of 3')")
    assert page.evaluate("document.activeElement.id") == "look-stop"
    page.keyboard.press("Enter")
    page.wait_for_selector("#look-status:has-text('Stopped.')")
    assert page.locator("#look-list > li").count() == 1, "what was seen stays"
    assert asked == ["Laptop", "Photos"]
    assert not page.is_visible("#look-stop")

    page.unroute_all()
    page.click("#look-start")
    page.wait_for_selector("#look-status:has-text('Done.')")
    assert page.locator("#look-list > li").count() == 3


def test_a_large_file_with_the_keyboard(form):
    """#381: leaving one out and keeping another, and nothing is saved by itself."""
    page, apps, config = form
    for name in ("a b.qcow2", "win.qcow2"):
        with open(apps / name, "wb") as file:
            file.write(b"QFI\xfb")
            file.truncate(2 * 10**9)
    before = config.read_text()
    page.set_viewport_size({"width": 390, "height": 800})
    page.click("[data-look-again]")
    _wait(page, "Found 1 database or app in the source. Found 2 large files to decide about.")
    assert not page.is_visible("#keep-large-files")
    assert _axe(page) == []
    page.get_by_role("button", name="Leave it out: a b.qcow2 is a virtual disk").focus()
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "excludes"
    assert page.input_value("#excludes") == "tmp\n/a b.qcow2"
    page.get_by_role("button", name="Keep it: win.qcow2 is a virtual disk").focus()
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "keep-large-files"
    assert page.input_value("#keep-large-files") == "win.qcow2"
    assert "there is then no backup of this file" in page.inner_text("[data-found]")
    assert _axe(page) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert config.read_text() == before
    page.click("#task-form button[type=submit]")
    page.wait_for_url("**/tasks/")
    task = yaml.safe_load(config.read_text())["tasks"][0]
    assert task["excludes"] == ["tmp", "/a b.qcow2"] and task["keep_large_files"] == ["win.qcow2"]
    page.goto("/tasks/Apps/edit")
    _wait(page, "Found 1 database or app in the source.")
    assert page.inner_text("[data-status]") == "Found 1 database or app in the source."
    page.fill("#keep-large-files", "")
    page.click("[data-look-again]")
    _wait(page, "Found 1 large file to decide about.")
