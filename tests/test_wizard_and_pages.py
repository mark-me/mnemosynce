"""The pages that exist twice, on their own and as a step of the setup wizard: the SSH keys, the
connections and the configuration editor. What each version offers, in every state (#288)."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
import yaml

from config import key_hosts
from web.setup_state import mark_setup_complete

WEB = Path(__file__).resolve().parents[1] / "src" / "web"
STATIC = WEB / "static" / "js"
TEMPLATES = WEB / "templates" / "web"
CONFIG = {
    "dir_backup_local": "/mnt/backup", "dir_backup_remote": "backup@nas:/volume1",
    "email_sender": "me@example.com", "email_report": "you@example.com",
    "schedule": {"cron": "0 4 * * *", "enabled": True},
    "tasks": [{"name": "laptop", "dir_source": "me@laptop:/home/me"}],
}
NTFY = {"NOTIFY_SERVICE": "ntfy", "NOTIFY_URL": "https://ntfy.example.com/backups"}
# The address, what its forms add to come back to it
KEYS = pytest.mark.parametrize("url, back", [
    ("/machines/", ""), ("/setup/ssh-keys", "?next=setup.step_ssh_keys")])
CONNECTIONS = pytest.mark.parametrize("url, script", [
    ("/machines/", "machines.js"), ("/setup/connections", "wizard_connections.js")])
MESSAGES = pytest.mark.parametrize("url", ["/general/", "/setup/connections"])
EDITORS = pytest.mark.parametrize("url, back", [
    ("/config/", ""), ("/setup/config", "?next=setup.step_config")])


class Page(HTMLParser):
    """The elements of the page's own part: ``(tag, attributes, text)``, the text with what is
    in the element; ``form`` in the attributes is the action of the form around it."""

    VOID = {"input", "br", "link", "meta", "hr", "img", "option"}

    def __init__(self, html: str):
        super().__init__()
        self.html = html[html.index("<main"):]
        self.elements, self._open = [], []
        self.feed(self.html)

    def handle_starttag(self, tag, attrs):
        form = next((e[1]["action"] for e in reversed(self._open) if e[0] == "form"), None)
        element = [tag, {"around": form, **dict(attrs)}, ""]
        self.elements.append(element)
        if tag not in self.VOID:
            self._open.append(element)

    def handle_endtag(self, tag):
        while self._open and self._open.pop()[0] != tag:
            pass

    def handle_data(self, data):
        for element in self._open:
            element[2] += data

    def all(self, tag: str, **attrs) -> list[tuple[dict, str]]:
        return [(a, " ".join(text.split())) for name, a, text in self.elements
                if name == tag and all(a.get(key) == value for key, value in attrs.items())]

    def one(self, id: str) -> tuple[str, dict, str]:
        found = [(tag, a, " ".join(text.split())) for tag, a, text in self.elements
                 if a.get("id") == id]
        assert len(found) == 1, f"{len(found)} elements with id {id}"
        return found[0]

    def ids(self) -> set[str]:
        return {a["id"] for _, a, _ in self.elements if "id" in a}

    def fields(self, action: str) -> list[str]:
        return [a["name"] for tag, a, _ in self.elements
                if a["around"] == action and "name" in a and a["name"] != "csrf_token"]


@pytest.fixture
def config(app, monkeypatch):
    """Write a configuration with these settings changed; None takes one out."""
    monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", ())

    def write(**changes):
        settings = {k: v for k, v in {**CONFIG, **changes}.items() if v is not None}
        app.config["CONFIG_PATH"].write_text(yaml.dump(settings, sort_keys=False))
    write()
    with app.app_context():
        mark_setup_complete()
    return write


@pytest.fixture
def show(app, config):
    web = app.test_client()
    return lambda url: Page(web.get(url).get_data(as_text=True))


@pytest.fixture
def add_key(app):
    def add(name, hosts=(), private=True):
        folder = app.config["SSH_KEY_DIR"]
        (folder / f"{name}.pub").write_text(f"ssh-ed25519 AAAA{name} test\n")
        if private:
            (folder / name).write_text("private")
        if hosts:
            key_hosts.tie(folder, name, list(hosts))
    return add


# --- the SSH keys --------------------------------------------------------------------

@KEYS
def test_a_key_can_be_made(show, url, back):
    page = show(url)
    action = f"/ssh-keys/generate{back}"
    assert page.fields(action) == ["name", "hosts", "comment"]
    name = page.one("key-name")[1]
    assert "required" in name and name["pattern"] == r"[A-Za-z0-9_\-]+"
    assert name["title"] == "Letters, numbers, hyphens and underscores only"
    assert page.one("key-hosts")[1]["list"] == "config-hosts"
    assert [a["value"] for a, _ in page.all("option")] == ["laptop", "nas"]
    assert [text for _, text in page.all("button", around=action)] == ["Generate"]
    assert [a["for"] for a, _ in page.all("label", around=action)] \
        == ["key-name", "key-hosts", "key-comment"]


@KEYS
def test_where_the_keys_are_saved_is_told(app, show, url, back):
    assert str(app.config["SSH_KEY_DIR"]) in [text for _, text in show(url).all("code")]


@KEYS
def test_each_key_can_be_copied_tied_and_deleted(show, add_key, url, back):
    add_key("laptop", ["laptop"])
    add_key("spare")
    page = show(url)
    for name in ("laptop", "spare"):
        (field, _), = page.all("input", **{"aria-label": f"The public key {name}"})
        assert field["value"] == f"ssh-ed25519 AAAA{name} test"
        copy, = page.all("button", **{"data-copy": field["id"]})
        assert copy[0]["aria-label"] == f"Copy the public key {name}"
    delete, hosts = f"/ssh-keys/delete{back}", f"/ssh-keys/hosts{back}"
    assert sorted(form["data-confirm"] for form, _ in page.all("form", action=delete)) \
        == [f"Delete key '{name}'? This cannot be undone." for name in ("laptop", "spare")]
    assert sorted(a["value"] for a, _ in page.all("input", around=delete, name="name")) \
        == ["laptop", "spare"]
    tied = zip(page.all("input", around=hosts, name="name"),
               page.all("input", around=hosts, name="hosts"), strict=True)
    assert {name["value"]: field["value"] for (name, _), (field, _) in tied} \
        == {"laptop": "laptop", "spare": ""}
    assert "private key was not found" not in page.html


@KEYS
def test_a_key_without_its_private_part_is_told(show, add_key, url, back):
    add_key("lost", private=False)
    assert "The file of the private key was not found: this key may not work." in show(url).html


@KEYS
def test_without_keys_the_page_says_so(show, add_key, url, back):
    assert re.search(r"No (SSH )?keys yet", show(url).html)
    add_key("laptop")
    assert not re.search(r"No (SSH )?keys yet", show(url).html)


def test_the_remote_store_comes_back_to_the_wizard(show):
    assert show("/setup/ssh-keys").all(
        "form", action="/ssh-keys/remote-store/generate?next=setup.step_ssh_keys")


@KEYS
def test_a_deleted_key_leaves_you_on_the_same_page(app, show, add_key, url, back):
    add_key("laptop")
    web = app.test_client()
    assert web.post(f"/ssh-keys/delete{back}", data={"name": "laptop"}).location == url


def test_the_wizard_goes_on_with_a_key_and_skips_without(show, add_key):
    def ways():
        return [(a["href"], text) for a, text in show("/setup/ssh-keys").all("a")
                if "btn" in a.get("class", "").split()]
    assert ways() == [("/setup/tasks", "Back"), ("/setup/connections", "Skip for now")]
    add_key("laptop")
    assert ways() == [("/setup/tasks", "Back"), ("/setup/connections", "Next")]


# --- the connections -----------------------------------------------------------------

def _wanted_ids(*tests: str) -> set[str]:
    """What a test needs on the page: its button, its results and the steps in there."""
    return {f"{name}{part}" for name in tests
            for part in ("-btn", "-results", "-steps")}


@pytest.mark.parametrize("url, script, tests", [
    ("/machines/", "machines.js", {"ssh"}),
    ("/general/", "message_tests.js", {"email", "notify"}),
    ("/setup/connections", "wizard_connections.js", {"ssh", "email", "notify"})])
def test_each_button_has_its_script(show, config, app, url, script, tests):
    app.config.update(NTFY)
    page = show(url)
    code = (STATIC / script).read_text()
    called = {a["onclick"].split("(")[0] for a, _ in page.all("button") if "onclick" in a}
    assert called and all(f"function {name}(" in code for name in called)
    addresses = page.one("connection-tests")[1]
    assert {name: addresses.get(f"data-{name}-url") for name in ("ssh", "email", "notify")} == {
        name: f"/connections/{address}" if name in tests else None
        for name, address in (("ssh", "ssh"), ("email", "email"), ("notify", "notification"))}


def test_the_page_tests_any_machine(show, app):
    page = show("/machines/")
    assert page.one("connection-tests")[1]["data-trust-url"] == "/connections/trust-host-key"
    assert _wanted_ids("ssh") | {"trust-btn"} <= page.ids()
    assert [page.one(f"ssh-{field}")[1].get("value") for field in ("user", "host", "path")] \
        == [None] * 3
    assert [page.one(f"{name}-btn")[1]["onclick"] for name in ("ssh", "trust")] \
        == ["runTest()", "runTrust()"]


def test_the_general_page_tests_the_email_and_the_notifications(show, app):
    app.config.update(NTFY)
    page = show("/general/")
    assert _wanted_ids("email", "notify") | {"email-test", "notification-test"} <= page.ids()
    assert "disabled" not in page.one("notify-btn")[1]


def test_the_wizard_tests_each_machine_of_the_configuration(show, app):
    app.config.update(NTFY)
    page = show("/setup/connections")
    addresses = page.one("connection-tests")[1]
    assert (addresses["data-create-dir-url"], addresses["data-copy-key-url"]) \
        == ("/connections/create-dir", "/connections/copy-key")
    machines = ("backup", "nas", "/volume1"), ("me", "laptop", "/home/me")
    for number, login in enumerate(machines, 1):
        assert tuple(page.one(f"ssh-{field}-{number}")[1]["value"]
                     for field in ("user", "host", "path")) == login
        assert page.one(f"ssh-btn-{number}")[1]["onclick"] == f"runSshTest({number})"
        assert {f"card-ssh-{number}", f"ssh-results-{number}", f"ssh-steps-{number}"} <= page.ids()
        assert page.one(f"badge-ssh-{number}")[2] == "Not tested"
    assert page.one("email-btn")[1]["onclick"] == "runEmailTest()"
    assert page.one("notify-btn")[1]["onclick"] == "runNotifyTest()"
    for card in ("email", "notify"):
        assert {f"card-{card}", f"{card}-results", f"{card}-steps"} <= page.ids()
        assert page.one(f"badge-{card}")[2] == "Not tested"
    assert "overall-banner" in page.ids()


@CONNECTIONS
def test_every_field_has_its_label(show, url, script):
    page = show(url)
    labelled = {a["for"]: text for a, text in page.all("label")}
    fields = [a["id"] for a, _ in page.all("input") if a.get("type") in ("text", "email")]
    assert fields and set(fields) == set(labelled)
    ssh = "" if url == "/machines/" else "-1"
    assert [labelled[f"ssh-{field}{ssh}"] for field in ("user", "host", "path")] \
        == ["User", "Host", "Folder (optional)"]


def test_the_wizard_offers_to_install_a_key(show, add_key):
    assert "copy-btn-1" not in show("/setup/connections").ids()
    add_key("store", ["nas"])
    page = show("/setup/connections")
    assert page.one("copy-form-1")[1]["data-key"] == "ssh-ed25519 AAAAstore test"
    assert page.one("copy-btn-1")[1]["data-bs-target"] == "#copy-form-1"
    assert page.one("copy-submit-1")[1]["onclick"] == "copyKey(1)"
    assert page.all("input", type="password")[0][0]["aria-label"] == "The password of backup@nas"
    assert "copy-btn-2" not in page.ids()       # that key is for the other machine


@MESSAGES
def test_the_mail_server_is_named(show, app, url):
    missing = "Its settings are not complete yet: the test says which one is missing."
    app.config.update(GMAIL_PASSWORD="")
    assert missing in " ".join(show(url).html.split())
    app.config.update(SMTP_HOST="mail.example.com", SMTP_PASSWORD="x")
    page = " ".join(show(url).html.split())
    assert "Sends a test email through mail.example.com:" in page and missing not in page


def test_only_the_wizard_fills_in_the_recipient(show):
    assert show("/setup/connections").one("email-recipient")[1]["value"] == "you@example.com"
    assert not show("/general/").one("email-recipient")[1].get("value")


def test_only_the_wizard_leaves_out_what_is_off(show, config):
    config(email_sender=None, email_report=None)
    assert not {"card-email", "email-btn", "card-notify"} & show("/setup/connections").ids()
    page = show("/general/")
    assert "email-btn" in page.ids() and "disabled" in page.one("notify-btn")[1]
    assert "Notifications are off." in page.html


@MESSAGES
def test_the_notifications(show, app, url):
    app.config.update(NTFY)
    page = show(url)
    assert "Sends a test notification through ntfy" in " ".join(page.html.split())
    assert "disabled" not in page.one("notify-btn")[1]
    app.config.update(NOTIFY_SERVICE="pigeon")
    page = show(url)
    assert "environment variables" in page.html and "not right" in page.html
    # The page says what is wrong itself, the wizard lets its test say it
    assert ("disabled" in page.one("notify-btn")[1]) == (url == "/general/")


# --- the configuration editor --------------------------------------------------------

@EDITORS
def test_the_editor(show, app, url, back):
    page = show(url)
    action = f"/config/{back}"
    tag, form, _ = page.one("editor-form")
    assert (tag, form["method"], form["action"]) == ("form", "post", action)
    assert page.fields(action) == ["raw_yaml"]
    tag, field, text = page.one("raw-yaml-input")
    assert (tag, field["aria-label"]) == ("textarea", "The configuration, as YAML")
    assert " ".join(app.config["CONFIG_PATH"].read_text().split()) == text
    assert {"codemirror-host", "lint-status", "editor-keys"} <= page.ids()
    assert "hidden" in page.one("editor-keys")[1]
    assert str(app.config["CONFIG_PATH"]) in [code for _, code in page.all("code")]


@EDITORS
def test_the_files_of_the_editor(app, config, url, back):
    page = app.test_client().get(url).get_data(as_text=True)
    assert len(re.findall(r'(?:src|href)="[^"]*(?:codemirror|js/config_editor\.js)', page)) == 8
    order = [page.index(name) for name in (
        "codemirror.min.css", "material-darker.min.css", ".CodeMirror {", "codemirror.min.js",
        "yaml.min.js", "matchbrackets.min.js", "closebrackets.min.js", "active-line.min.js",
        "js/config_editor.js")]
    assert order == sorted(order)


@EDITORS
def test_the_editor_says_what_is_wrong(app, show, url, back):
    assert "This is not right yet:" not in show(url).html
    app.config["CONFIG_PATH"].write_bytes(b"# caf\xe9 <b>\n")     # not UTF-8: it cannot be read
    page = show(url)
    alert, = [text for a, text in page.all("div") if "alert-danger" in a.get("class", "").split()]
    assert alert.startswith("This is not right yet:") and "UTF-8" in alert
    assert "editor-form" in page.ids()


def test_a_refused_save_keeps_what_was_typed(app, config):
    page = Page(app.test_client().post("/config/", data={"raw_yaml": "tasks: <b>\n"})
                .get_data(as_text=True))
    assert page.one("raw-yaml-input")[2] == "tasks: <b>"
    assert "This is not right yet:" in page.html and "<b>" not in page.html


def _buttons(page: Page) -> list[str]:
    return [text for tag, a, text in ((t, a, " ".join(x.split())) for t, a, x in page.elements)
            if tag in ("a", "button") and "btn" in a.get("class", "").split()]


def test_the_buttons_of_the_editor(show, app):
    assert _buttons(show("/config/")) == ["History", "Save", "Discard changes", "Cancel"]
    assert _buttons(show("/setup/config")) == ["Back", "Save configuration", "Next"]
    app.config["CONFIG_PATH"].unlink()
    assert _buttons(show("/config/")) == ["History", "Save", "Cancel"]
    assert _buttons(show("/setup/config")) == ["Back", "Save configuration"]


SAVE_IN_WIZARD = "/config/?next=setup.step_config"
REFUSED = "tasks: [{name: <b>a</b>}] # mine\n"


def _refused(app) -> Page:
    response = app.test_client().post(SAVE_IN_WIZARD, data={"raw_yaml": REFUSED})
    assert response.status_code == 422
    return Page(response.get_data(as_text=True))


def test_a_refused_save_in_the_wizard_stays_in_the_wizard(app, config):
    before = app.config["CONFIG_PATH"].read_text()
    page = _refused(app)
    assert "wizard-stepper" in page.html                        # the steps are still there
    assert page.one("editor-form")[1]["action"] == SAVE_IN_WIZARD
    assert page.one("raw-yaml-input")[2] == REFUSED.strip()     # what was typed too
    alerts = [text for a, text in page.all("div") if "alert-danger" in a.get("class", "").split()]
    assert len(alerts) == 1 and alerts[0].startswith("This is not right yet:")   # told once
    assert "Not saved yet" in page.html and "<b>a" not in page.html
    assert app.config["CONFIG_PATH"].read_text() == before


def test_after_a_refused_save_the_way_back_stays_open(app, config):
    assert _buttons(_refused(app)) == ["Back", "Save configuration"]
    app.config["CONFIG_PATH"].unlink()
    assert _buttons(_refused(app)) == ["Back", "Save configuration"]
    app.config["CONFIG_PATH"].write_text("tasks: [")            # the forms cannot use this
    assert _buttons(_refused(app)) == ["Save configuration"]


def test_a_better_save_goes_on_in_the_wizard(app, config):
    web, good = app.test_client(), app.config["CONFIG_PATH"].read_text() + "# better\n"
    web.post(SAVE_IN_WIZARD, data={"raw_yaml": REFUSED})
    assert web.post(SAVE_IN_WIZARD, data={"raw_yaml": good}).location == "/setup/config"
    assert app.config["CONFIG_PATH"].read_text() == good


# --- one place for what they share ----------------------------------------------------

@pytest.mark.parametrize("page, step", [
    ("machines", "wizard_ssh_keys"), ("machines", "wizard_connections"),
    ("config_editor", "wizard_config")])
def test_what_both_have_is_in_a_template_of_its_own(page, step):
    """An element both versions name is in a template they share. The form of the editor and
    what holds the tests differ: they post and look elsewhere."""
    def ids(name):
        return set(re.findall(r'\bid="([^"]+)"', (TEMPLATES / f"{name}.html").read_text()))
    assert ids(page) & ids(step) <= {"editor-form", "connection-tests"}
