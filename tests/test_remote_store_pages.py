"""The snapshots of the remote store in the web UI (#422): the pages, which open without a
connection, the part that is looked up there, why it cannot be had, and the way to it when the
local store is gone.

The store is a folder on this machine, so what it says is real. The last part has a browser, and
runs with the accessibility tests.
"""

import shutil
import threading
import time
import zipfile

import pytest
import yaml

from backup_server import pins, remote_snapshots
from backup_server.database import LogDB
from backup_server.remote_snapshots import CannotLook, Snapshots
from backup_server.stop import Stopped
from backup_server.store_marker import MARKER
from tests.test_accessibility import _axe
from tests.test_connections_in_browser import finished  # noqa: F401 (fixture)
from tests.test_first_setup import LOGIN, chromium, new_server  # noqa: F401 (fixtures)
from web import remote_browser

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")

PAGE = "/snapshots/photos/remote/"
DAY = "2026-12-18"


def _fill(root):
    """A local and a remote store; the remote one has a snapshot more, and a pinned one."""
    local, there = root / "local" / "photos", root / "remote" / "photos"
    (local / DAY).mkdir(parents=True)
    (there / DAY / "a & b" / "deep #1").mkdir(parents=True)
    (there / DAY / "a & b" / "deep #1" / "in.txt").write_text("x")
    (there / DAY / "<b>.txt").write_text("bold")
    (there / DAY / "link").symlink_to("/etc")
    (there / "2026-12-17").mkdir()
    pins.write(there, {DAY: "before <moving>"})
    return {"dir_backup_local": str(local.parent), "dir_backup_remote": str(there.parent),
            "tasks": [{"name": "photos", "dir_source": "/s"},
                      {"name": "docs", "dir_source": "/d"}]}


@pytest.fixture
def stores(app, tmp_path):
    app.config["CONFIG_PATH"].write_text(yaml.dump(_fill(tmp_path)))
    return tmp_path


@pytest.fixture
def no_look(monkeypatch):
    def look(*_args, **_kwargs):
        raise AssertionError("it looked on the remote store")
    monkeypatch.setattr(remote_snapshots, "snapshots", look)
    monkeypatch.setattr(remote_snapshots, "folder", look)


def _html(client, url: str) -> str:
    response = client.get(url)
    assert response.status_code == 200, (url, response.status_code)
    return response.get_data(as_text=True)


# --- the pages -----------------------------------------------------------------------


def test_no_page_connects_by_itself(client, stores, no_look):
    for url in ("/snapshots/", "/snapshots/photos/", PAGE, f"{PAGE}{DAY}/?path=a"):
        assert _html(client, url)


def test_the_choice_between_the_stores(client, stores):
    local, there = _html(client, "/snapshots/photos/"), _html(client, PAGE)
    for html in (local, there):
        assert f'href="{PAGE}"' in html and 'href="/snapshots/photos/"' in html
    assert str(stores / "remote") in there


@pytest.mark.parametrize("url", [
    "/snapshots/other/remote/", f"/snapshots/other/remote/{DAY}/", f"{PAGE}logs/",
    f"{PAGE}{DAY}/?path=../2026-12-17", f"{PAGE}{DAY}/?path=a//b"])
def test_what_is_no_task_snapshot_or_path_is_not_found(client, stores, no_look, url):
    for look in ("", ("&" if "?" in url else "?") + "look=1"):
        assert client.get(url + look).status_code == 404


def test_the_pages_need_a_login(app, client, stores):
    app.config["APP_ENV"] = "production"
    for url in (PAGE, f"{PAGE}?look=1", f"{PAGE}{DAY}/?look=1"):
        assert client.get(url).status_code == 302, url


# --- what is there -------------------------------------------------------------------


def test_the_snapshots_there_with_what_is_pinned_and_only_there(client, stores):
    html = _html(client, f"{PAGE}?look=1")
    assert "<html" not in html
    assert html.index(DAY) < html.index("Pinned") < html.index("2026-12-17")
    assert "before &lt;moving&gt;" in html
    assert html.count("Only on the remote store") == 1
    assert html.index("2026-12-17") < html.index("Only on the remote store")


def test_a_task_without_snapshots_there_says_so(client, stores):
    assert "No snapshots of this task there yet" in _html(client, "/snapshots/docs/remote/?look=1")


def test_a_folder_there(client, stores):
    html = _html(client, f"{PAGE}{DAY}/?look=1")
    assert "&lt;b&gt;.txt" in html and "<b>.txt" not in html
    assert "→ /etc (a link, not followed)" in html
    assert f'href="{PAGE}{DAY}/?path=a+%26+b"' in html or f'{DAY}/?path=a%20%26%20b"' in html
    deep = _html(client, f"{PAGE}{DAY}/?path=a+%26+b/deep+%231&look=1")
    assert "in.txt" in deep and "1 file or folder" in deep


def test_a_folder_that_is_gone_and_a_link(client, stores):
    for path in ("gone", "link"):
        response = client.get(f"{PAGE}{DAY}/?path={path}&look=1")
        assert response.status_code == 404 and response.mimetype == "text/plain"


def test_a_folder_the_login_may_not_read(client, stores, monkeypatch):
    def folder(*_args):
        raise PermissionError
    monkeypatch.setattr(remote_snapshots, "folder", folder)
    response = client.get(f"{PAGE}{DAY}/?look=1")
    assert response.status_code == 403 and "may not read" in response.get_data(as_text=True)


@pytest.mark.parametrize("why, shown", [
    ("no answer within 20 seconds", "geen antwoord binnen 20 seconden"),
    ("the connection was closed too early", "de verbinding is te vroeg verbroken"),
    ("The folder /mnt/b cannot be opened there", "De map /mnt/b kan daar niet worden geopend"),
    ("ssh could not be started: no ssh", "ssh kon niet starten: no ssh"),
    ("ssh: connect to host nas port 22: No route to host", "No route to host"),
])
def test_why_it_cannot_look_in_the_language_of_the_page(client, stores, monkeypatch, why, shown):
    def snapshots(*_args):
        raise CannotLook(why)
    monkeypatch.setattr(remote_snapshots, "snapshots", snapshots)
    response = client.get(f"{PAGE}?look=1", headers={"Accept-Language": "nl"})
    assert response.status_code == 502
    text = response.get_data(as_text=True)
    assert text.startswith("Kan niet op de externe opslag kijken: ") and shown in text


# --- a machine that answers slowly ---------------------------------------------------


@pytest.fixture
def slow(monkeypatch):
    """A remote store that answers only when a look is stopped, or after ``free`` is set."""
    free, started = threading.Event(), threading.Semaphore(0)

    def snapshots(_store, _task, _ssh_config, stop):
        started.release()
        while not free.is_set():
            stop.check()
            time.sleep(0.01)
        return Snapshots()

    monkeypatch.setattr(remote_snapshots, "snapshots", snapshots)
    monkeypatch.setattr(remote_browser, "_places",
                        threading.BoundedSemaphore(remote_browser.MAX_LOOKS))
    monkeypatch.setattr(remote_browser, "_WAIT", 0.2)
    yield free, started
    free.set()


def _ask(app, page: str, answers: list) -> threading.Thread:
    def ask():
        with app.test_client() as client:
            answers.append(client.get(f"{PAGE}?look={page}").status_code)
    thread = threading.Thread(target=ask)
    thread.start()
    return thread


def test_a_page_that_asks_again_stops_its_look_and_no_other(app, client, stores, slow):
    free, started = slow
    first, other, second = [], [], []
    threads = [_ask(app, "one", first), _ask(app, "two", other)]
    assert started.acquire(timeout=5) and started.acquire(timeout=5)
    threads.append(_ask(app, "one", second))
    threads[0].join(5)
    assert first == [409] and other == [] and second == []
    free.set()
    for thread in threads:
        thread.join(5)
    assert other == [200] and second == [200]
    assert remote_browser._going == {}


def test_only_so_many_looks_at_a_time_and_other_pages_go_on(app, client, stores, slow):
    free, started = slow
    answers = []
    threads = [_ask(app, str(n), answers) for n in range(remote_browser.MAX_LOOKS)]
    for _ in threads:
        assert started.acquire(timeout=5)
    assert client.get(f"{PAGE}?look=more").status_code == 429
    assert client.get("/snapshots/photos/").status_code == 200
    free.set()
    for thread in threads:
        thread.join(5)
    assert answers == [200] * remote_browser.MAX_LOOKS


def test_a_look_that_is_stopped_gives_its_place_back(client, stores, monkeypatch):
    def snapshots(*_args):
        raise Stopped
    monkeypatch.setattr(remote_snapshots, "snapshots", snapshots)
    for _ in range(remote_browser.MAX_LOOKS + 1):
        assert client.get(f"{PAGE}?look=1").status_code == 409


# --- the local store is gone ---------------------------------------------------------


def test_a_local_store_that_is_gone_leads_to_the_remote_one(app, client, stores):
    marker = stores / "local" / MARKER
    marker.write_text("")
    with LogDB(str(app.config["DB_PATH"])) as log_db:
        log_db.mark_store(str(stores / "local"))
    assert "store-gone" not in _html(client, "/snapshots/")
    assert "store-gone" not in _html(client, "/snapshots/photos/")

    marker.unlink()
    tasks, one = _html(client, "/snapshots/"), _html(client, "/snapshots/photos/")
    assert 'id="store-gone"' in tasks and f'href="{PAGE}"' in tasks
    assert 'id="store-gone"' in one and "Open the snapshots on the remote store" in one
    # What only the remote store has cannot be said now
    assert "Only on the remote store" not in _html(client, f"{PAGE}?look=1")


def test_a_new_server_does_not_miss_its_store(client, stores):
    assert "store-gone" not in _html(client, "/snapshots/")


# --- in a browser --------------------------------------------------------------------


@pytest.fixture
def window(new_server, chromium, finished):  # noqa: F811
    base, data = new_server
    (data / "backup_config.yml").write_text(yaml.dump(_fill(data)))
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
    yield page, data
    assert problems == []


@pytest.mark.accessibility
def test_walking_the_folders_and_back(window):
    page, _data = window
    page.goto("/snapshots/photos/")
    page.click("#store-choice a >> text=Remote store")
    page.focus(f"#remote-list a >> text={DAY}")
    page.keyboard.press("Enter")
    page.click("#entries a >> text=a & b")
    page.click("#entries a >> text=deep #1")
    page.wait_for_selector("#entries >> text=in.txt")
    assert "path=a+%26+b/deep+%231" in page.url.replace("%20", "+").replace("%2F", "/")
    assert "deep #1" in page.title()
    assert page.evaluate("document.activeElement.textContent") == f"{DAY} /a & b/deep #1"
    page.go_back()
    page.wait_for_selector("#entries a >> text=deep #1")
    page.reload()   # the address is that of what is shown
    page.click("#path-bar a")
    page.wait_for_selector("#entries >> text=<b>.txt")
    page.click("#remote-part >> text=All snapshots")
    page.wait_for_selector("#remote-list")


@pytest.mark.accessibility
def test_what_is_there_stays_when_the_store_does_not_answer(window):
    page, data = window
    page.goto(f"{PAGE}{DAY}/")
    page.wait_for_selector("#entries a")
    address = page.url
    (data / "remote").rename(data / "off")
    page.click("#entries a >> text=a & b")
    page.wait_for_selector("#remote-problem:visible")
    assert "cannot be opened there" in page.inner_text("#remote-problem")
    assert page.is_visible("#remote-problem a[href='/machines/']")
    assert page.is_visible("#entries a >> text=a & b") and page.url == address
    assert page.is_hidden("#remote-looking")
    assert _axe(page) == []

    (data / "off").rename(data / "remote")
    page.click("#remote-problem button")
    page.wait_for_selector("#entries a >> text=deep #1")
    assert page.is_hidden("#remote-problem") and page.url != address


@pytest.mark.accessibility
def test_downloading_and_a_download_that_cannot_start(window):
    page, data = window
    page.goto(f"{PAGE}{DAY}/?path=a+%26+b/deep+%231")
    page.wait_for_selector("#entries")
    with page.expect_download() as file:
        page.click("[aria-label='Download in.txt']")
    assert file.value.path().read_text() == "x"
    with page.expect_download() as folder:
        page.click("#download-folder")
    assert folder.value.suggested_filename == "deep #1.zip"
    assert zipfile.ZipFile(folder.value.path()).read("deep #1/in.txt") == b"x"

    (data / "remote" / "photos" / DAY / "a & b" / "deep #1" / "in.txt").unlink()
    page.click("[aria-label='Download in.txt']")
    page.wait_for_selector(".alert >> text=is not on the remote store")
    page.wait_for_selector("#entries >> text=This folder is empty.")


@pytest.mark.accessibility
def test_from_a_local_store_that_is_gone_to_the_remote_one(window):
    page, data = window
    with LogDB(str(data / "log.db")) as log_db:
        log_db.mark_store(str(data / "local"))
    page.goto("/snapshots/")
    assert _axe(page) == []
    page.goto("/snapshots/photos/")
    assert _axe(page) == []
    page.click("#store-gone a.alert-link")
    page.wait_for_selector("#remote-list")


@pytest.mark.accessibility
def test_after_the_session_ended_it_goes_to_the_login(window):
    page, _data = window
    page.goto(PAGE)
    page.wait_for_selector("#remote-list")
    page.context.clear_cookies()
    page.click(f"#remote-list a >> text={DAY}")
    page.wait_for_url("**/login**")
