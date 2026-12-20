"""What changed between two snapshots of a task (#104)."""

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
import yaml

from web import snapshot_browser as browser
from web.snapshot_compare import compare

SCRIPTS = Path(__file__).parent.parent / "src" / "web" / "static" / "js"
OLD, NEW = "2026-12-17", "2026-12-18"


@pytest.fixture(autouse=True)
def search_place(monkeypatch):
    monkeypatch.setattr(browser, "_searches", threading.BoundedSemaphore(browser.MAX_SEARCHES))


def _write(path: Path, text: str, mtime: float = 1_700_000_000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (mtime, mtime))
    return path


@pytest.fixture
def task(app, tmp_path):
    """Two snapshots as the backup makes them: an unchanged file is a hard
    link to the one before, a changed file is a new file."""
    root = tmp_path / "store"
    task = root / "photos"
    old, new = task / OLD, task / NEW
    new.mkdir(parents=True)
    os.link(_write(old / "same.txt", "same"), new / "same.txt")  # unchanged
    _write(old / "edited.txt", "short")
    _write(new / "edited.txt", "much longer now", mtime=1_700_000_500)
    os.chmod(_write(old / "perms.txt", "p"), 0o644)
    os.chmod(_write(new / "perms.txt", "p"), 0o600)          # rights only
    _write(old / "gone.txt", "gone")
    _write(new / "new.txt", "new!")
    _write(new / "photos" / "2026" / "a.jpg", "a" * 100)      # a whole new folder
    _write(new / "photos" / "2026" / "b.jpg", "b" * 50)
    _write(old / "photos" / "old" / "c.jpg", "c" * 30)        # a whole folder gone
    (old / "link").symlink_to("same.txt")
    (new / "link").symlink_to("edited.txt")                    # points elsewhere
    (old / "steady").symlink_to("same.txt")
    (new / "steady").symlink_to("same.txt")                    # a new link, same target
    _write(old / "thing", "file")
    _write(new / "thing" / "inside.txt", "dir")                # a file became a folder
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(root), "dir_backup_remote": "/r",
        "tasks": [{"name": "photos", "dir_source": "/s"}],
    }))
    return task


def _done(task, base="", **kw) -> dict:
    old = task / OLD / base if (task / OLD / base).is_dir() else None
    new = task / NEW / base if (task / NEW / base).is_dir() else None
    return list(compare(old, new, base, **kw))[-1]


def _paths(done, group) -> list[str]:
    return [f["path"] for f in done["groups"][group]["files"]]


# --- the comparison -----------------------------------------------------------------


def test_the_changes_are_grouped(task):
    done = _done(task)
    assert _paths(done, "added") == [
        "new.txt", "photos/2026/a.jpg", "photos/2026/b.jpg", "thing/inside.txt"]
    assert _paths(done, "removed") == ["gone.txt", "photos/old/c.jpg", "thing"]
    assert _paths(done, "changed") == ["edited.txt", "link", "perms.txt"]
    assert done["groups"]["added"]["size"] == 4 + 100 + 50 + 3


def test_a_change_of_rights_only_is_marked(task):
    changed = {f["path"]: f for f in _done(task)["groups"]["changed"]["files"]}
    assert changed["perms.txt"]["change"] == "rights"
    assert changed["edited.txt"]["change"] == "content"
    assert (changed["edited.txt"]["old_size"], changed["edited.txt"]["size"]) == (5, 15)


def test_a_link_is_marked_as_one(task):
    changed = {f["path"]: f for f in _done(task)["groups"]["changed"]["files"]}
    assert changed["link"]["link"] is True
    assert "link" not in changed["edited.txt"]


def test_the_same_file_and_a_link_with_the_same_target_did_not_change(task):
    done = _done(task)
    every = [p for g in ("added", "changed", "removed") for p in _paths(done, g)]
    assert "same.txt" not in every and "steady" not in every


def test_the_changes_are_counted_per_folder_largest_first(task):
    folders = _done(task)["folders"]
    assert [f["path"] for f in folders][:2] == ["photos", ""]
    photos = folders[0]
    assert (photos["added"], photos["removed"], photos["size"]) == (2, 1, 180)


def test_a_folder_compares_on_its_own(task):
    done = _done(task, "photos")
    assert _paths(done, "added") == ["photos/2026/a.jpg", "photos/2026/b.jpg"]
    assert _paths(done, "removed") == ["photos/old/c.jpg"]
    assert [f["path"] for f in done["folders"]] == ["photos/2026", "photos/old"]


def test_a_folder_in_one_snapshot_only(task):
    assert _paths(_done(task, "photos/2026"), "added") == ["photos/2026/a.jpg", "photos/2026/b.jpg"]
    assert _paths(_done(task, "photos/old"), "removed") == ["photos/old/c.jpg"]


def test_beyond_the_limit_files_are_counted_not_listed(task):
    added = _done(task, max_listed=1)["groups"]["added"]
    assert (len(added["files"]), added["more"], added["count"]) == (1, 3, 4)


def test_a_comparison_says_how_far_it_is(task, monkeypatch):
    monkeypatch.setattr("web.snapshot_compare._HEARTBEAT", 3)
    events = list(compare(task / OLD, task / NEW))
    assert any(e["type"] == "progress" for e in events)


# --- the pages ----------------------------------------------------------------------


def _lines(response) -> list[dict]:
    try:
        return [json.loads(line) for line in response.get_data(as_text=True).splitlines()]
    finally:
        response.close()


def test_the_snapshot_list_offers_to_compare_the_newest_two(client, task):
    html = client.get("/snapshots/photos/").get_data(as_text=True)
    form = html[html.index('id="compare"'):]
    assert f"<option selected>{OLD}</option>" in form.split('id="new"')[0]
    assert f"<option selected>{NEW}</option>" in form.split('id="new"')[1]


def test_the_page_asks_for_the_changes(client, task):
    url = f"/snapshots/photos/compare?old={OLD}&new={NEW}&path=photos"
    html = client.get(url).get_data(as_text=True)
    changes = f"/snapshots/photos/compare/changes?old={OLD}&amp;new={NEW}&amp;path=photos"
    assert f'data-url="{changes}"' in html
    assert "js/snapshot_compare.js" in html


def test_the_older_snapshot_is_always_on_the_left(client, task):
    response = client.get(f"/snapshots/photos/compare?old={NEW}&new={OLD}")
    assert response.status_code == 302
    assert response.headers["Location"] == f"/snapshots/photos/compare?old={OLD}&new={NEW}"


def test_the_changes_stream(client, task):
    events = _lines(client.get(f"/snapshots/photos/compare/changes?old={OLD}&new={NEW}"))
    done = events[-1]
    assert done["type"] == "done"
    assert done["groups"]["added"]["size_text"] == "157 B"
    assert done["groups"]["changed"]["files"][0]["old_size_text"] == "5 B"


@pytest.mark.parametrize("query", [
    f"old={OLD}&new=2026-12-20", f"old=..&new={NEW}", f"old={OLD}&new={NEW}&path=nothing",
    f"old={OLD}&new={NEW}&path=../photos", f"old={OLD}&new={NEW}&path=same.txt",
])
def test_only_folders_of_the_tasks_snapshots_compare(client, task, query):
    assert client.get(f"/snapshots/photos/compare?{query}").status_code == 404
    assert client.get(f"/snapshots/photos/compare/changes?{query}").status_code == 404


def test_comparing_needs_a_login(app, client, task):
    app.config["APP_ENV"] = "production"
    assert client.get(f"/snapshots/photos/compare?old={OLD}&new={NEW}").status_code == 302
    assert client.get(f"/snapshots/photos/compare/changes?old={OLD}&new={NEW}").status_code == 302


def test_one_comparison_or_search_runs_at_a_time(client, task):
    assert browser.try_search()
    try:
        response = client.get(f"/snapshots/photos/compare/changes?old={OLD}&new={NEW}")
        assert response.status_code == 429
    finally:
        browser.release_search()


def test_a_comparison_that_is_stopped_gives_its_place_back(client, task):
    response = client.get(f"/snapshots/photos/compare/changes?old={OLD}&new={NEW}",
                          buffered=False)
    next(iter(response.response))
    response.close()
    assert browser.try_search()
    browser.release_search()


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
@pytest.mark.parametrize("script", ["snapshot_compare.js", "snapshot_find.js"])
def test_the_scripts_are_valid_javascript(script):
    subprocess.run(["node", "--check", str(SCRIPTS / script)], check=True, capture_output=True)
