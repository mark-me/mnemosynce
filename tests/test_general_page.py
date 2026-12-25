"""The General page: the settings that concern every task (#254)."""

import html
import re

import pytest
import yaml

from web import config_history as history
from web import setup_state

CONFIG = """\
# My backups
dir_backup_local: /backups   # the big disk
dir_backup_remote: backup@nas:/volume1/backups
email_sender: me@example.com
email_report: me@example.com
schedule: {cron: "0 4 * * *", enabled: true}
tasks: []   # none yet
"""
FORM = {"local_path": "/backups", "remote_kind": "remote", "remote_login": "backup@nas",
        "remote_path": "/volume1/backups",
        "email": "on", "email_sender": "me@example.com", "email_report": "me@example.com",
        "email_admin": "", "store_warning_days": "", "sync_bandwidth_limit": "",
        "monthly_check": "on"}


@pytest.fixture
def config(app, tmp_path, monkeypatch):
    path = tmp_path / "backup_config.yml"
    path.write_text(CONFIG)
    monkeypatch.setitem(app.config, "CONFIG_PATH", path)
    with app.app_context():
        monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
        monkeypatch.setattr("web.routes.config_editor.is_setup_complete", lambda app: True)
        yield path


def _page(response) -> str:
    return html.unescape(response.get_data(as_text=True))


def test_the_form_shows_the_settings_and_their_defaults(client, config):
    page = _page(client.get("/general/"))
    assert 'name="email_report"\n                 value="me@example.com"' in page
    assert 'placeholder="14"' in page and "Empty: 14 days." in page
    assert 'value="/backups"' in page and 'value="/volume1/backups"' in page
    assert 'value="backup@nas" placeholder' in page and '<option value="backup@nas">' in page
    assert 'href="/schedule/"' in page


def test_a_save_changes_only_that_setting(client, config):
    response = client.post("/general/save", data={**FORM, "store_warning_days": "30"})
    assert response.headers["Location"] == "/general/"
    assert config.read_text() == CONFIG.replace(
        "schedule:", "store_warning_days: 30\nschedule:")
    assert history.versions(config)[0]["source"] == "settings_form"
    assert "General page" in _page(client.get("/config/history/"))


def test_email_is_switched_off(client, config):
    client.post("/general/save", data={**FORM, "email": ""})
    assert "email" not in config.read_text()
    assert "# the big disk" in config.read_text()


@pytest.mark.parametrize("changed, message", [
    ({"store_warning_days": "0"},
     "store_warning_days must be a whole number of days, 1 or more."),
    ({"sync_bandwidth_limit": "5000"}, "sync_bandwidth_limit must be a speed such as"),
    ({"email_report": ""}, "email_sender is set without email_report"),
    ({"email_report": "", "email_sender": ""}, "or switch email off."),
])
def test_a_wrong_value_is_refused_and_told_as_it_is_typed(client, config, changed, message):
    typed = client.post("/general/check", data={**FORM, **changed}).get_json()
    assert len(typed["errors"]) == 1 and message in typed["errors"][0]
    response = client.post("/general/save", data={**FORM, **changed})
    assert response.status_code == 422
    assert message in _page(response)
    assert f'value="{next(iter(changed.values()))}"' in _page(response)   # as it was typed
    assert config.read_text() == CONFIG


def test_a_form_that_is_right_gives_no_errors(client, config):
    assert client.post("/general/check", data=FORM).get_json()["errors"] == []


# --- another store ------------------------------------------------------------------


def _confirmed(response) -> str:
    return re.search(r'name="confirmed" value="([^"]*)"', _page(response)).group(1)


def test_another_local_store_is_written_after_it_was_confirmed(client, config, tmp_path):
    new = tmp_path / "new"
    new.mkdir()
    form = {**FORM, "local_path": str(new)}
    asked = client.post("/general/save", data=form)
    assert "The snapshots stay in /backups: they are not moved" in _page(asked)
    assert f"starts from nothing in {new}" in _page(asked)
    assert "The second copies" not in _page(asked)
    assert config.read_text() == CONFIG
    confirmed = _confirmed(asked)
    # Changed once more after it was asked: asked again
    again = client.post("/general/save", data={**form, "local_path": "/x", "confirmed": confirmed})
    assert again.status_code == 422 and config.read_text() == CONFIG
    saved = client.post("/general/save", data={**form, "confirmed": confirmed})
    assert saved.headers["Location"] == "/general/"
    assert config.read_text() == CONFIG.replace(": /backups ", f": {new} ")


def test_another_machine_for_the_remote_store_leads_to_the_connection_test(client, config):
    form = {**FORM, "remote_login": "backup@vault"}
    typed = client.post("/general/check", data=form).get_json()
    notes = [note["text"] for note in typed["notes"]]
    assert notes[0].startswith("The second copies stay in backup@nas:/volume1/backups")
    assert any("no trusted host key for vault" in note for note in notes)
    saved = client.post("/general/save", data={
        **form, "confirmed": _confirmed(client.post("/general/save", data=form))})
    assert saved.headers["Location"] == "/connections/"
    assert "dir_backup_remote: backup@vault:/volume1/backups\n" in config.read_text()


def test_a_folder_on_this_server_as_the_remote_store(client, config):
    form = {**FORM, "remote_kind": "local", "remote_path": "/not/there"}
    notes = client.post("/general/check", data=form).get_json()["notes"]
    assert any('Folder not found: "/not/there" (dir_backup_remote)' in n["text"] for n in notes)
    assert not any("host key" in n["text"] for n in notes)


def test_a_slash_at_the_end_is_no_other_store(client, config):
    saved = client.post("/general/save", data={**FORM, "local_path": "/backups/"})
    assert saved.headers["Location"] == "/general/"


def test_a_form_without_a_store_is_refused(client, config):
    response = client.post("/general/save", data={**FORM, "local_path": ""})
    assert response.status_code == 422
    assert "These settings are missing: dir_backup_local" in _page(response)


def test_the_mail_server_and_notifications_are_shown_with_their_test(
        app, client, config, monkeypatch):
    page = _page(client.get("/general/"))
    assert 'href="/connections/#email-test"' in page
    assert 'href="/connections/#notification-test"' in page
    tests = client.get("/connections/").get_data(as_text=True)
    assert 'id="email-test"' in tests and 'id="notification-test"' in tests
    monkeypatch.setitem(app.config, "SMTP_HOST", "mailhost")
    monkeypatch.setitem(app.config, "NOTIFY_SERVICE", "ntfy")
    monkeypatch.setitem(app.config, "NOTIFY_URL", "https://ntfy.example.com/backups")
    monkeypatch.setitem(app.config, "SMTP_PASSWORD", "secret")
    page = _page(client.get("/general/"))
    assert "mailhost:" in page and "ntfy" in page and "secret" not in page


def test_a_file_that_is_not_yaml_is_told_with_a_link_to_the_line(client, config):
    config.write_text(broken := "dir_backup_local: /b\ntasks:\n  - name: [a\nx: 1\n")
    page = _page(client.get("/general/"))
    assert "YAML syntax error on line 4" in page and 'href="/config/?line=4"' in page
    assert "<form method=\"post\" action=\"/general/save\"" not in page
    assert client.post("/general/save", data=FORM).status_code == 422
    assert config.read_text() == broken


def test_a_file_the_form_cannot_write_into_is_told(client, config):
    # Between braces, and a setting twice
    config.write_text(text := "{email_admin: a@b, " + str(yaml.safe_load(CONFIG))[1:-1]
                      + ", email_admin: c@d}")
    response = client.post("/general/save", data={**FORM, "store_warning_days": "3"})
    assert response.status_code == 422
    assert "Change them in the configuration editor." in _page(response)
    assert config.read_text() == text


def test_the_page_waits_for_setup_but_opens_when_the_file_broke_afterwards(
        app, client, config, monkeypatch):
    monkeypatch.setattr("web.routes.general.is_setup_complete", setup_state.is_setup_complete)
    config.write_text("tasks: [\n")
    monkeypatch.setattr("web.routes.general.was_finished", lambda app: False)
    assert client.get("/general/").headers["Location"] == "/setup/"
    monkeypatch.setattr("web.routes.general.was_finished", lambda app: True)
    assert "YAML syntax error on line" in _page(client.get("/general/"))
