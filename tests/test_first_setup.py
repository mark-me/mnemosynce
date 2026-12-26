"""From the first page of an empty installation to its first backup, in a browser (#258).

A new user's way in, in English and in Dutch: the login, the forms of the setup wizard and the
first run, which copies with the real rsync into two local stores. No page with the YAML editor
is opened. It runs with the accessibility tests, which have Chromium, and is skipped or fails
without it as they do.
"""

import re
import shutil
import threading
import time

import pytest
import yaml
from werkzeug.serving import make_server

from config.config import BaseConfig
from tests.test_accessibility import _missing, sync_playwright
from web.scheduler import is_run_active

LOGIN = ("admin", "a long test password")


@pytest.fixture
def new_server(tmp_path):
    """Mnemosynce as it is installed, with an empty data folder: its address and the folder."""
    from web.app import create_app

    data = tmp_path / "data"
    data.mkdir()

    class Config(BaseConfig):
        APP_ENV = "production"
        TESTING = True   # no scheduler thread: the backup is started by hand
        DATA_ROOT = data
        CONFIG_PATH = data / "backup_config.yml"
        DB_PATH = data / "log.db"
        SSH_KEY_DIR = data / "ssh"
        KNOWN_HOSTS_PATH = data / "ssh" / "known_hosts"
        SSH_CONFIG_PATH = data / "ssh" / "ssh_config"
        ADMIN_USER, ADMIN_PASSWORD = LOGIN
        SECRET_KEY = "first-setup"

    server = make_server("127.0.0.1", 0, create_app(Config()), threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", data
    server.shutdown()
    thread.join()


@pytest.fixture
def chromium():
    if sync_playwright is None:
        _missing("Playwright (uv run --extra screenshots)")
    if not shutil.which("rsync"):
        _missing("rsync")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:
            _missing(f"Playwright's Chromium: {exc}")
        yield browser
        browser.close()


@pytest.mark.accessibility
@pytest.mark.parametrize("locale, first_task, done", [
    ("en-GB", "The first task", "Completed"), ("nl-NL", "De eerste taak", "Klaar")])
def test_from_the_first_page_to_the_first_backup(new_server, chromium, tmp_path, locale,
                                                 first_task, done):
    base, data = new_server
    photos, local, remote = (tmp_path / name for name in ("photos", "local", "remote"))
    for folder in (photos / "cache", local, remote):
        folder.mkdir(parents=True)
    (photos / "cat.jpg").write_text("a cat")
    (photos / "cache" / "thumb").write_text("left out")

    page = chromium.new_context(locale=locale).new_page()
    page.set_default_timeout(15_000)
    problems, visited = [], []
    page.on("pageerror", lambda exc: problems.append(str(exc)))
    page.on("framenavigated", lambda frame: visited.append(frame.url.removeprefix(base)))

    page.goto(base)
    page.fill("input[name=username]", LOGIN[0])
    page.fill("input[name=password]", LOGIN[1])
    page.click("main button[type=submit]")

    page.wait_for_url("**/setup/stores")
    assert page.get_attribute("html", "lang") == locale[:2]
    page.fill("#local-path", str(local))
    page.fill("#remote-path", str(remote))
    page.uncheck("#email")
    page.click("#stores-form button[type=submit]")

    page.wait_for_url("**/setup/tasks")
    assert first_task in page.inner_text("h1")
    page.fill("#name", "photos")
    page.fill("#source-path", str(photos))
    page.fill("#excludes", "cache/")
    page.click("#task-form button[type=submit]")
    page.wait_for_selector("#task-list")
    assert "photos" in page.inner_text("#task-list")
    page.click("#next-btn")

    page.wait_for_url("**/setup/schedule")
    page.fill("input[name=cron]", "0 2 * * *")
    page.check("input[name=enabled]")
    page.click("form[action*='/schedule/save'] button[type=submit]")
    page.wait_for_load_state()
    page.click("form[action$='/setup/complete'] button >> nth=0")

    page.wait_for_url("**/dashboard/")
    page.click("main form[action$='/schedule/run-now'] button")
    page.wait_for_url("**/progress/")
    # The run counts as active from the click on, so this never sees the end of an earlier one
    deadline = time.monotonic() + 30
    while is_run_active() and time.monotonic() < deadline:
        time.sleep(0.1)
    page.reload()
    page.wait_for_selector(f"#status-badge:has-text('{done}')")

    for store in (local, remote):
        copies = list(store.glob("photos/**/cat.jpg"))
        assert copies and copies[0].read_text() == "a cat", store
        assert not list(store.glob("photos/**/thumb")), store
    page.goto(base + "/dashboard/")
    assert "photos" in page.inner_text("main")
    config = yaml.safe_load((data / "backup_config.yml").read_text())
    assert config["schedule"] == {"cron": "0 2 * * *", "enabled": True}
    assert problems == []
    assert not [url for url in visited if re.match(r"/(setup/)?config", url)]
