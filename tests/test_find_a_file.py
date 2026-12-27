"""Find a file in all snapshots of a task, with its versions (#102)."""

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
import yaml

from tests.test_remote_store_pages import (  # noqa: F401 (fixtures)
    chromium,
    finished,
    new_server,
    window,
)
from web import snapshot_browser as browser

SCRIPT = Path(__file__).parent.parent / "src" / "web" / "static" / "js" / "snapshot_find.js"


@pytest.fixture(autouse=True)
def search_place(monkeypatch):
    """Every test starts with the place for a search free."""
    monkeypatch.setattr(browser, "_searches", threading.BoundedSemaphore(browser.MAX_SEARCHES))


@pytest.fixture
def task(app, tmp_path):
    """Five snapshots as the backup makes them: an unchanged file is a hard
    link to the one in the snapshot before."""
    root = tmp_path / "store"
    task = root / "photos"
    days = [task / f"2026-12-{d}" for d in (15, 16, 17, 18, 19)]
    for day in days:
        (day / "docs").mkdir(parents=True)
    a = days[0] / "docs" / "invoice.pdf"
    a.write_text("first")
    (days[0] / "notes.txt").write_text("n")
    os.link(a, days[1] / "docs" / "invoice.pdf")                  # unchanged
    b = days[2] / "docs" / "invoice.pdf"
    b.write_text("second, longer")                                # changed
    os.link(b, days[3] / "docs" / "invoice.pdf")
    os.link(b, days[4] / "docs" / "invoice.pdf")
    (days[2] / "old").mkdir()
    c = days[2] / "old" / "Invoice-2025.pdf"
    c.write_text("old")
    (days[4] / "old").mkdir()
    os.link(c, days[4] / "old" / "Invoice-2025.pdf")             # gone on the 18th, back
    (days[4] / "invoice-link.pdf").symlink_to("docs/invoice.pdf")   # a link: not a file
    (days[4] / "elsewhere").symlink_to(str(days[0]))                # a link to a folder
    (task / ".in-progress-2026-12-20" / "docs").mkdir(parents=True)
    (task / ".in-progress-2026-12-20" / "docs" / "invoice.pdf").write_text("x")
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(root), "dir_backup_remote": "/r",
        "tasks": [{"name": "photos", "dir_source": "/s"}],
    }))
    return task


def _files(events) -> dict[str, list[tuple[str, str]]]:
    """Per path its versions as (first, last), from the last event about it."""
    files = {}
    for event in events:
        if event["type"] == "file":
            files[event["path"]] = [(v["first"], v["last"]) for v in event["versions"]]
    return files


# --- the search ---------------------------------------------------------------------


def test_each_version_has_the_dates_it_was_there(task):
    events = list(browser.find_files(task, "INVOICE"))
    assert _files(events) == {
        "docs/invoice.pdf": [("2026-12-15", "2026-12-16"), ("2026-12-17", "2026-12-19")],
        "old/Invoice-2025.pdf": [("2026-12-17", "2026-12-17"), ("2026-12-19", "2026-12-19")],
    }
    assert events[-1] == {"type": "done", "files": 2, "more": 0, "total": 5}


def test_results_come_after_each_snapshot_oldest_first(task):
    order = [(e["type"], e.get("snapshot") or e.get("path"))
             for e in browser.find_files(task, "invoice") if e["type"] != "done"]
    assert order[:4] == [("snapshot", "2026-12-15"), ("file", "docs/invoice.pdf"),
                         ("snapshot", "2026-12-16"), ("file", "docs/invoice.pdf")]


def test_a_version_has_its_size_and_time(task):
    events = list(browser.find_files(task, "invoice.pdf"))
    last = [e for e in events if e["type"] == "file"][-1]["versions"]
    assert [v["size"] for v in last] == [5, 14]
    assert all(isinstance(v["mtime"], float) for v in last)


def test_links_and_runs_in_progress_are_not_searched(task):
    files = _files(browser.find_files(task, "invoice"))
    assert "invoice-link.pdf" not in files
    assert not [p for p in files if p.startswith("elsewhere/")]


def test_beyond_the_limit_files_are_counted_not_listed(task):
    events = list(browser.find_files(task, ".", max_found=1))
    assert len(_files(events)) == 1
    assert events[-1]["more"] == 2


def test_a_search_says_where_it_is_in_a_large_snapshot(task, monkeypatch):
    monkeypatch.setattr(browser, "_HEARTBEAT", 2)
    events = list(browser.find_files(task, "nothing matches this"))
    assert any(e["type"] == "progress" for e in events)
    assert events[-1]["files"] == 0


# --- the route ----------------------------------------------------------------------


def _lines(response) -> list[dict]:
    try:
        return [json.loads(line) for line in response.get_data(as_text=True).splitlines()]
    finally:
        response.close()


def test_the_results_stream_with_links_to_each_version(client, task):
    response = client.get("/snapshots/photos/find?q=invoice")
    assert response.mimetype == "application/x-ndjson"
    files = [e for e in _lines(response) if e["type"] == "file"]
    old = [e for e in files if e["path"] == "old/Invoice-2025.pdf"][-1]["versions"][-1]
    assert old["browse"] == "/snapshots/photos/2026-12-19/?path=old"
    assert old["download"] == "/snapshots/photos/2026-12-19/download?path=old/Invoice-2025.pdf"
    assert old["size_text"] == "3 B" and old["mtime_text"]
    top = [e for e in files if e["path"] == "docs/invoice.pdf"][-1]["versions"][0]
    assert top["browse"] == "/snapshots/photos/2026-12-16/?path=docs"


@pytest.mark.parametrize("query", ["", "   ", "a/b", "x" * 201])
def test_a_search_needs_part_of_a_name(client, task, query):
    response = client.get("/snapshots/photos/find", query_string={"q": query})
    assert response.status_code == 400


def test_only_a_task_of_the_configuration_can_be_searched(client, task):
    assert client.get("/snapshots/other/find?q=x").status_code == 404


def test_the_search_needs_a_login(app, client, task):
    app.config["APP_ENV"] = "production"
    assert client.get("/snapshots/photos/find?q=x").status_code == 302


def test_one_search_runs_at_a_time(client, task):
    assert browser.try_search()
    try:
        assert client.get("/snapshots/photos/find?q=x").status_code == 429
    finally:
        browser.release_search()


def test_a_search_that_is_stopped_gives_its_place_back(client, task):
    response = client.get("/snapshots/photos/find?q=invoice", buffered=False)
    next(iter(response.response))
    response.close()  # the page stopped reading
    assert browser.try_search()
    browser.release_search()


def test_the_page_has_the_search(client, task):
    html = client.get("/snapshots/photos/").get_data(as_text=True)
    assert 'data-url="/snapshots/photos/find"' in html
    assert "js/snapshot_find.js" in html


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_the_script_is_valid_javascript():
    subprocess.run(["node", "--check", str(SCRIPT)], check=True, capture_output=True)


# --- names that no address can hold --------------------------------------------------


def _odd_names(snapshot):
    """A file and a folder with a name that is not UTF-8, and one with a backslash."""
    old = os.fsencode(str(snapshot))
    os.makedirs(old + b"/old\xff")
    for name in (b"/old\xff/rose.jpg", b"/rose\xe9.jpg", b"/rose\\.jpg", b"/rose.jpg"):
        with open(old + name, "w") as file:
            file.write("x")


def test_a_name_that_no_address_can_hold_is_found_without_a_link(client, task):
    _odd_names(task / "2026-12-15")
    found = {e["path"]: e["versions"][0] for e in _lines(client.get(
        "/snapshots/photos/find?q=rose")) if e["type"] == "file"}
    assert found["rose.jpg"]["browse"] and found["rose.jpg"]["download"]
    for path in (os.fsdecode(b"rose\xe9.jpg"), "rose\\.jpg"):
        assert found[path]["browse"] and found[path]["download"] is None
    inside = found[os.fsdecode(b"old\xff/rose.jpg")]
    assert inside["browse"] is None and inside["download"] is None


@pytest.mark.accessibility
def test_finding_and_comparing_go_on_past_such_a_name(window):  # noqa: F811
    page, data = window
    task = data / "local" / "photos"
    (task / "2026-12-17").mkdir()
    _odd_names(task / "2026-12-18")
    page.goto("/snapshots/photos/?q=rose")
    page.wait_for_selector("#find-status >> text=4 files found")
    assert page.locator("#found >> text=(only in the zip of the folder)").count() == 3
    page.goto("/snapshots/photos/compare?old=2026-12-17&new=2026-12-18")
    page.wait_for_selector("#compare-result:not([hidden])")
    assert page.locator("#files-added tbody tr").count() == 4
    assert page.locator("#by-folder tbody a").count() == 0
    assert page.locator("#files-added tbody >> text=after").count() == 3
