"""The databases and apps in the source, on the task form in a browser (#325): "Use this" with the
keyboard, what it fills in and what it leaves as it is, and looking again.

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
    _wait(page, "No database or app found that needs something.")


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
    _wait(page, "Could not look for databases in the source")
    page.fill("#source-path", "")
    page.keyboard.press("Tab")
    page.wait_for_selector("#found-in-source", state="hidden")


def test_a_task_is_saved_while_it_still_looks(form):
    page, _apps, _config = form
    page.route("**/tasks/look", lambda route: None)
    page.goto("/tasks/Apps/edit")
    _wait(page, "Looking for databases in the source")
    page.click("#task-form button[type=submit]")
    page.wait_for_url("**/tasks/")
