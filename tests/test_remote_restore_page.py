"""Restoring from the remote store in the web UI (#425): what the page says, starting it, its two
steps in the progress, stopping it, and the run history.

The remote store is a folder on this machine, reached through a stand-in for ``ssh``. The last part
has a browser, and runs with the accessibility tests.
"""

import re
import shutil
import time

import pytest
import yaml

from backup_server import remote_snapshots
from backup_server.database import LogDB
from backup_server.remote_restore import FETCHED, STOPPED_RESTORE
from backup_server.store_marker import MARKER
from tests.test_accessibility import _axe
from tests.test_connections_in_browser import finished  # noqa: F401 (fixture)
from tests.test_first_setup import LOGIN, chromium, new_server  # noqa: F401 (fixtures)
from tests.test_remote_restore import DAY, _all, _ssh, _write, away, disk, source  # noqa: F401
from tests.test_remote_restore import room as local_task  # noqa: F401
from web import runs
from web.dashboard_data import get_task_history
from web.run_state import state
from web.setup_state import get_setup_status

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")

PAGE = f"/snapshots/docs/remote/{DAY}/restore"


def _config(store: str, source, tmp_path) -> dict:  # noqa: F811
    return {"dir_backup_local": str(tmp_path / "local"), "dir_backup_remote": store,
            "tasks": [{"name": "docs", "dir_source": str(source)}]}


@pytest.fixture
def web(app, away, source, local_task, tmp_path):  # noqa: F811
    app.config["CONFIG_PATH"].write_text(yaml.dump(_config(away, source, tmp_path)))
    return tmp_path


def _part(client, path: str) -> str:
    response = client.get(PAGE, query_string={"path": path, "look": "1"})
    assert response.status_code == 200, response.get_data(as_text=True)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", response.get_data(as_text=True)))


def _wait(until, seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.02)


def _run(client, path: str, mode: str = "replace") -> dict:
    response = client.post(PAGE, data={"path": path, "mode": mode})
    assert response.status_code == 302 and response.location == "/activity/"
    _wait(lambda: not runs.is_run_active())
    return state.snapshot()


def _history(app) -> dict:
    return get_task_history(app.config["DB_PATH"], "docs")[0]


# --- the page ---------------------------------------------------------------------------


def test_the_page_opens_without_connecting(client, web, monkeypatch):
    monkeypatch.setattr(remote_snapshots, "measure",
                        lambda *_a, **_k: pytest.fail("it looked on the remote store"))
    assert client.get(f"{PAGE}?path=work").status_code == 200


def test_a_folder_has_a_way_to_restore_it_and_what_is_in_it(client, web):
    html = client.get(f"/snapshots/docs/remote/{DAY}/?path=work&look=1").get_data(as_text=True)
    for path in ("work", "work/a.txt", "work/sub"):
        assert f'href="{PAGE}?path={path}"' in html
    top = client.get(f"/snapshots/docs/remote/{DAY}/?look=1").get_data(as_text=True)
    assert "Restore this folder" not in top   # not a whole snapshot


def test_what_it_says_before_it_starts(client, web, source, monkeypatch):  # noqa: F811
    monkeypatch.setattr("web.routes.remote_snapshots.room_free", lambda _folder: 5_000_000)
    text = _part(client, "work")
    assert f"{DAY}/work/ on the remote store" in text
    assert f"{source}/work/ on this machine" in text
    assert "2 files, 12 B" in text
    assert ("8.2 kB on this server while it runs, of 5.0 MB free in "
            f"{web / 'local' / 'docs'}") in text
    assert "Everything is fetched from the remote store first" in text
    assert "too little room" not in text
    assert "Put this file" in _part(client, "letter.txt")


def test_too_little_room_is_told_and_the_button_is_off(client, web, monkeypatch):
    monkeypatch.setattr("web.routes.remote_snapshots.room_free", lambda _folder: 8000)
    html = client.get(f"{PAGE}?path=work&look=1").get_data(as_text=True)
    assert "There is too little room to fetch it" in html
    assert re.search(r'id="restore-start" disabled', html)


def test_a_folder_that_takes_too_long_to_count(client, web, tmp_path, monkeypatch):
    # The store says what it is, and then goes on counting
    _ssh(tmp_path, monkeypatch, "echo 'kind dir'; exec sleep 30")
    monkeypatch.setattr(remote_snapshots.measure, "__defaults__", tuple(
        0.6 if value == remote_snapshots.TIME_LIMIT else value
        for value in remote_snapshots.measure.__defaults__))
    text = _part(client, "work")
    assert "Not counted: that took too long. The restore counts it first." in text
    assert "free in" in text and "too little room" not in text


def test_without_the_local_store_it_fetches_to_the_data_folder(app, client, web):
    app.config["DB_PATH"].parent.mkdir(parents=True, exist_ok=True)
    with LogDB(str(app.config["DB_PATH"])) as log_db:
        log_db.mark_store(str(web / "local"))     # and its marker is not there
    assert f"free in {app.config['DB_PATH'].parent}" in _part(client, "work")
    assert _run(client, "work")["success"]
    assert list((web / "local" / "docs").iterdir()) == []
    assert not (app.config["DB_PATH"].parent / FETCHED).exists()
    (web / "local" / MARKER).touch()
    assert f"free in {web / 'local' / 'docs'}" in _part(client, "work")


def test_a_store_on_this_server_needs_no_room(app, client, web, disk, source):  # noqa: F811
    app.config["CONFIG_PATH"].write_text(yaml.dump(
        _config(str(disk.parent.parent), source, web)))
    text = _part(client, "work")
    assert "free in" not in text and "is fetched" not in text
    snap = _run(client, "work")
    assert snap["success"] and [step["name"] for step in snap["steps"]] == ["restore"]
    assert _history(app)["remote"]


@pytest.mark.parametrize("url", [
    PAGE, f"{PAGE}?path=../x", f"/snapshots/other/remote/{DAY}/restore?path=work",
    "/snapshots/docs/remote/logs/restore?path=work"])
def test_what_cannot_be_restored_is_not_found(client, web, url):
    assert client.get(url).status_code == 404
    address, _q, query = url.partition("?")
    assert client.post(address, data={"path": query.removeprefix("path="),
                                      "mode": "keep"}).status_code == 404


def test_the_page_needs_a_login(app, client, web):
    app.config["APP_ENV"] = "production"
    assert client.get(f"{PAGE}?path=work&look=1").status_code == 302


# --- the restore -----------------------------------------------------------------------------


def test_it_fetches_puts_back_and_goes_into_the_history(app, client, web, source):  # noqa: F811
    snap = _run(client, "work")
    assert snap["success"] and not snap["stoppable"]
    assert [(s["name"], s["state"]) for s in snap["steps"]] == [
        ("fetch", "success"), ("restore", "success")]
    assert snap["restore"]["files"] == snap["restore"]["files_total"] == 2
    assert _all(source / "work") == {"a.txt": "a then", "sub/b.txt": "b then",
                                     "extra.txt": "made later"}
    run = _history(app)
    assert run["success"] and run["remote"]
    assert run["steps"][0]["dir_from"] == f"{DAY}/work on the remote store"
    html = client.get("/activity/").get_data(as_text=True)
    assert "A file or folder of the remote store put back in the source." in html


def test_it_keeps_the_current_version_beside_it(client, web, source):  # noqa: F811
    assert _run(client, "letter.txt", "keep")["success"]
    assert sorted(_all(source))[1].startswith("letter.txt.before-restore-")


def test_a_choice_is_needed_and_the_page_comes_back(client, web):
    response = client.post(PAGE, data={"path": "work"})
    assert response.location == f"{PAGE}?path=work"
    assert not runs.is_run_active()


def test_a_backup_that_runs_goes_first(client, web, source):  # noqa: F811
    assert runs.try_reserve_run()
    try:
        assert "a restore can start when it has finished" in _part(client, "work")
        assert client.post(PAGE, data={"path": "work", "mode": "replace"}).location != "/activity/"
    finally:
        runs.release_run()
    assert (source / "work" / "a.txt").read_text() == "a now, longer"


def test_a_failure_while_fetching(app, client, web, disk, source, monkeypatch):  # noqa: F811
    _ssh(web, monkeypatch, 'case $cmd in "rsync --server --sender"*) exit 12;; esac')
    snap = _run(client, "work")
    assert snap["success"] is False
    assert [s["state"] for s in snap["steps"]] == ["failed", "pending"]
    assert (source / "work" / "a.txt").read_text() == "a now, longer"
    assert "Nothing was changed." in _history(app)["steps"][0]["message"]


def test_it_stops_while_it_fetches(app, client, web, source, monkeypatch):  # noqa: F811
    _ssh(web, monkeypatch, f"case $cmd in \"rsync --server --sender\"*) touch '{web}/waits'; "
                           "exec sleep 60;; esac")
    client.post(PAGE, data={"path": "work", "mode": "replace"})
    _wait((web / "waits").exists)
    snap = state.snapshot()
    assert snap["stoppable"] and snap["steps"][0]["state"] == "running"
    client.post("/progress/stop", data={"run": snap["run"]})
    _wait(lambda: not runs.is_run_active())
    snap = state.snapshot()
    assert snap["stopped"] and [s["state"] for s in snap["steps"]] == ["stopped", "pending"]
    assert (source / "work" / "a.txt").read_text() == "a now, longer"
    run = _history(app)
    assert run["stopped"] and run["steps"][0]["message"] == STOPPED_RESTORE
    assert not run["success"] and not runs.stop_run()


def test_a_click_that_comes_too_late_says_so(client, web, monkeypatch):
    class PuttingBack:
        @staticmethod
        def stop() -> bool:
            return False

    monkeypatch.setattr(runs, "_current_restore", PuttingBack())
    state.start("a restore", kind="restore", steps=("fetch", "restore"))
    try:
        state.step_running("fetch")
        assert state.snapshot()["stoppable"]
        state.step_done("fetch", success=True)
        state.step_running("restore")
        assert not state.snapshot()["stoppable"]
        html = client.post("/progress/stop", data={"run": state.run},
                           follow_redirects=True).get_data(as_text=True)
        assert "the files are being put back already" in html
        assert not state.snapshot()["stopping"]
    finally:
        state.finish(success=True)


def test_a_restore_from_before_this_version_stays_in_the_history(app, client, web):
    db = app.config["DB_PATH"]
    db.parent.mkdir(parents=True, exist_ok=True)
    with LogDB(str(db)) as log_db:
        log_db.db.execute("ALTER TABLE restore_run DROP COLUMN remote")
        log_db.db.execute("INSERT INTO restore_run (id_task, dt_start, dt_end, success, snapshot, "
                          "path) VALUES ('docs', 1, 2, 1, '2026-01-01', 'a.txt')")
        log_db.db.commit()
    for _when in ("before the database is written to", "after it"):
        run = _history(app)
        assert run["steps"][0]["dir_from"] == "2026-01-01/a.txt" and not run["remote"]
        with LogDB(str(db)):
            pass


# --- in a browser ------------------------------------------------------------------------------


@pytest.mark.accessibility
@pytest.mark.parametrize("width", [320, 1280])
def test_from_a_folder_to_the_restore_with_the_keyboard(
        app, new_server, chromium, finished, away, source, local_task, tmp_path,  # noqa: F811
        monkeypatch, width):
    base, data = new_server
    (data / "backup_config.yml").write_text(yaml.dump(_config(away, source, tmp_path)))
    ready = dict.fromkeys(get_setup_status(app), True)
    monkeypatch.setattr("web.setup_state.get_setup_status", lambda _app: ready)
    context = chromium.new_context(base_url=base, locale="en-GB",
                                   viewport={"width": width, "height": 640},
                                   reduced_motion="reduce")
    page = context.new_page()
    try:
        page.goto("/login")
        page.fill("input[name=username]", LOGIN[0])
        page.fill("input[name=password]", LOGIN[1])
        page.click("main button[type=submit]")
        page.wait_for_url(lambda url: "/login" not in url)
        page.goto(f"/snapshots/docs/remote/{DAY}/?path=work")
        page.focus("[aria-label='Restore sub']")
        page.keyboard.press("Enter")
        page.wait_for_selector("#restore-plan")
        assert page.url.endswith("/restore?path=work/sub")
        assert page.evaluate("document.activeElement.dataset.title") == "Restore work/sub"
        assert page.title() == "Restore work/sub - Mnemosynce"
        assert page.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert _axe(page) == []
        page.click("text=Back to the snapshot")
        page.wait_for_selector("#entries")
        page.go_back()
        page.wait_for_selector("#restore-plan")
        page.focus("#mode-replace")
        page.keyboard.press("Space")
        page.focus("#restore-start")
        page.keyboard.press("Enter")
        page.wait_for_url("**/activity/")
        page.wait_for_function(
            "() => /Completed/.test(document.getElementById('status-badge').textContent)")
        assert page.locator("#step-fetch").count() == 1
        assert _axe(page) == []
    finally:
        context.close()
    assert (source / "work" / "sub" / "b.txt").read_text() == "b then"
