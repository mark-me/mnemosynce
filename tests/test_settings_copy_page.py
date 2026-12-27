"""The copy of the settings on the remote store in the web UI: choosing and trying the recovery
password, what the page tells for the day this server is gone, and the dashboard (#437)."""

import html
import re
import shutil
import time

import pytest
import yaml

from backup_server import export_file, settings_copy
from backup_server.database import LogDB
from backup_server.settings_copy import FILE, load
from backup_server.store_marker import MARKER
from config import key_hosts
from config.version import app_version
from tests.helpers import make_task_status
from web.routes import settings_copy as routes
from web.settings_copy import sender

PASSWORD = "correct horse battery"
OTHER = "another long password"
DAY = 86400

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(export_file, "_KDF", {"name": "scrypt", "n": 2**10, "r": 8, "p": 1})
    monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", ())
    monkeypatch.setattr(settings_copy, "server_name", lambda: "attic")
    monkeypatch.setattr("web.routes.transfer.is_setup_complete", lambda _app: True)


@pytest.fixture()
def disk(tmp_path):
    folder = tmp_path / "store"
    folder.mkdir()
    (folder / MARKER).touch()
    return folder


@pytest.fixture()
def data(app, disk):
    """The data folder of an app with that remote store."""
    _configure(app, str(disk))
    return app.config["DATA_ROOT"]


def _configure(app, store: str) -> None:
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": "/backups", "dir_backup_remote": store,
        "tasks": [{"name": "docs", "dir_source": "/docs"}]}))


def _text(response) -> str:
    """What a page says, on one line."""
    page = re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", response.get_data(as_text=True),
                  flags=re.S)
    return " ".join(html.unescape(page).split())


def _choose(client, password=PASSWORD, again=None, server="Attic") -> str:
    return _text(client.post("/transfer/copy/password", follow_redirects=True, data={
        "password": password, "password_again": again or password, "server": server}))


def _post(client, what: str, **data) -> str:
    return _text(client.post(f"/transfer/copy/{what}", data=data, follow_redirects=True))


# --- the password -----------------------------------------------------------------------------


def test_choosing_a_password_makes_a_copy_at_once(client, data, disk):
    page = _text(client.get("/transfer/"))
    assert "Nobody can find a lost recovery password back" in page
    page = _choose(client)
    kept = load(data)
    assert kept.name.startswith("mnemosynce-attic-") and "The copy is on the remote store." in page
    blob = (disk / kept.name).read_bytes()
    assert export_file.unpack(export_file.decrypt(blob, PASSWORD, app_version()))


@pytest.mark.parametrize("password, again, why", [
    ("short", "short", "at least 10 characters"), (PASSWORD, OTHER, "not the same")])
def test_a_password_that_is_refused(client, data, disk, password, again, why):
    assert why in _choose(client, password, again)
    assert load(data) is None and [p.name for p in disk.iterdir()] == [MARKER]


def test_trying_the_password(client, data):
    _choose(client)
    assert "it opens the copy" in _post(client, "try", password=PASSWORD)
    assert "This is not the recovery password" in _post(client, "try", password=OTHER)
    assert "This is not the recovery password" in _post(client, "try")


def test_another_password_while_the_store_is_away(client, data, disk):
    """The copy there still opens with the one before it, and the page says so."""
    _choose(client)
    (disk / MARKER).unlink()
    page = _choose(client, OTHER)
    assert "its drive may not be mounted" in page
    assert "still opens with the password before this one" in page
    assert "still opens with the one before it" in _post(client, "try", password=OTHER)
    (disk / MARKER).touch()
    page = _post(client, "now")
    assert "The copy is on the remote store." in page
    assert "still opens with" not in page and "The last try failed" not in page


def test_the_password_and_the_key_are_in_no_answer(client, data, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "the login of the admin")
    answers = [
        client.post("/transfer/copy/password", data={
            "password": PASSWORD, "password_again": PASSWORD, "server": "attic"}),
        client.post("/transfer/copy/password", data={
            "password": OTHER, "password_again": PASSWORD}),
        client.post("/transfer/copy/try", data={"password": PASSWORD}),
        client.post("/transfer/copy/now"), client.get("/transfer/"), client.get("/dashboard/")]
    key = yaml.safe_load((data / FILE).read_text())["key"]
    with client.session_transaction() as session:
        said = str(dict(session))
    for answer in answers:
        said += answer.get_data(as_text=True) + str(answer.headers)
    assert "ADMIN_PASSWORD" in said
    for secret in (PASSWORD, OTHER, key, "the login of the admin"):
        assert secret not in said


def test_a_copy_that_takes_long_does_not_hold_the_page(client, data, monkeypatch):
    monkeypatch.setattr(routes, "WAIT", 0)
    monkeypatch.setattr(settings_copy, "make", lambda *_args: time.sleep(0.5))
    assert "still being sent" in _choose(client)
    assert sender.wait(10)


# --- what a person needs ------------------------------------------------------------------------


def test_what_you_need_on_that_day(app, client, data, monkeypatch):
    monkeypatch.setattr(settings_copy, "make", lambda *_args: None)
    monkeypatch.setenv("GMAIL_PASSWORD", "secret")
    monkeypatch.setattr(key_hosts, "mounted_keys", lambda: ["/root/.ssh/id_rsa"])
    _configure(app, "backup@nas:/my backups")
    _choose(client)
    page, name = _text(client.get("/transfer/")), load(data).name
    assert "Machine nas Login backup , with its password" in page
    assert f"Folder /my backups File {name} Recovery password" in page
    assert f"scp 'backup@nas:/my backups/{name}' ." in page
    assert "GMAIL_PASSWORD" in page and "/root/.ssh/id_rsa" in page and "NOTIFY_URL" not in page
    assert "Last copy: none yet" in page


def test_a_store_on_this_server(client, data, disk):
    _choose(client)
    page = _text(client.get("/transfer/"))
    assert f"cp {disk}/{load(data).name} ." in page and "Machine " not in page


def test_without_a_remote_store_or_a_finished_setup_there_is_no_such_part(app, client, data,
                                                                          monkeypatch):
    assert "A copy on the remote store" in _text(client.get("/transfer/"))
    _configure(app, "")
    assert "A copy on the remote store" not in _text(client.get("/transfer/"))
    _configure(app, "/store")
    monkeypatch.setattr("web.routes.transfer.is_setup_complete", lambda _app: False)
    assert "A copy on the remote store" not in _text(client.get("/transfer/"))


# --- the dashboard ----------------------------------------------------------------------------


def _ran(data, days_ago: float) -> None:
    status = make_task_status("docs")
    status["dt_task_start"] = status["dt_task_end"] = time.time() - days_ago * DAY
    with LogDB(data / "log.db") as db:
        db.add_task_run(status)


def _warned(client) -> str | None:
    page = client.get("/dashboard/").get_data(as_text=True)
    found = re.search(r'id="settings-copy">.*?</div>\s*(?=<form|</div>)', page, re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", found[0].split(">", 1)[1]).split()) if found else None


def test_the_dashboard_says_that_there_is_no_copy_until_told_otherwise(client, data):
    assert "The remote store has no copy of your settings and keys" in _warned(client)
    assert "does not ask for a copy of the settings any more" in _post(client, "without")
    assert _warned(client) is None and load(data) is None
    assert "You chose to do without a copy" in _text(client.get("/transfer/"))
    _choose(client)
    assert load(data) and _warned(client) is None


def test_doing_without_does_not_take_a_password_away(client, data):
    _choose(client)
    _post(client, "without")
    assert load(data)


def test_the_dashboard_says_that_the_first_copy_failed(client, data, disk):
    (disk / MARKER).unlink()
    _choose(client)
    assert "There is no copy of the settings on the remote store yet." in _warned(client)
    assert "its drive may not be mounted" in _warned(client)


def test_a_copy_in_another_store_than_the_one_in_use(app, client, data):
    _choose(client)
    _configure(app, "/another store")
    assert "There is no copy of the settings" in _warned(client)
    assert "Last copy: none yet" in _text(client.get("/transfer/"))


@pytest.mark.parametrize("copied, ran, says", [
    (0, 0, False), (6, 0, False), (8, 0, True), (30, 29, False), (30, None, False)])
def test_a_copy_that_is_behind_the_backups(client, data, copied, ran, says):
    """More than a week older than the last backup. Without backups it does not age."""
    _choose(client)
    kept = settings_copy.replace(load(data), made=time.time() - copied * DAY)
    settings_copy._save(data, kept)
    if ran is not None:
        _ran(data, ran)
    assert ("more than a week older than the last backup" in (_warned(client) or "")) is says


def test_in_dutch(client, data, disk):
    (disk / MARKER).unlink()
    dutch = {"Accept-Language": "nl"}
    page = _text(client.post("/transfer/copy/password", headers=dutch, follow_redirects=True, data={
        "password": PASSWORD, "password_again": PASSWORD, "server": "zolder"}))
    assert "Het herstelwachtwoord is gekozen." in page
    assert "misschien niet aangekoppeld" in page
