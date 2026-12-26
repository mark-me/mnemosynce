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
        monkeypatch.setattr("web.config_save.is_setup_complete", lambda app: True)
        yield path


def _page(response) -> str:
    return html.unescape(response.get_data(as_text=True))


def test_the_form_shows_the_settings_and_their_defaults(client, config):
    page = _page(client.get("/general/"))
    assert re.search(r'name="email_report"\s+value="me@example.com"', page)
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


# --- when reports are emailed --------------------------------------------------------

REPORTS = {"email_when": "every_run", "email_summary_day": "monday", "email_summary_time": "08:00"}
WEEKLY = {"email_when": "weekly", "email_summary_day": "friday", "email_summary_time": "18:30"}


def test_when_reports_are_emailed_is_shown(client, config):
    page = _page(client.get("/general/"))
    assert re.search(r'value="every_run" checked', page)
    assert '<option value="monday" selected>' in page and 'value="08:00"' in page
    config.write_text(CONFIG + "email_when: weekly\nemail_summary_day: Friday\n"
                               "email_summary_time: 18:30\n")       # YAML reads a number here
    page = _page(client.get("/general/"))
    chosen, = re.findall(r'name="email_when"[^>]*value="([^"]*)" checked', page)
    assert chosen == "weekly"
    assert '<option value="friday" selected>' in page and 'value="18:30"' in page


def test_when_reports_are_emailed_is_saved_with_the_rest(client, config):
    response = client.post("/general/save",
                           data={**FORM, **WEEKLY, "email_report": "you@example.com"})
    assert response.headers["Location"] == "/general/"
    assert config.read_text() == CONFIG.replace("report: me@", "report: you@").replace(
        "schedule:", "email_when: weekly\nemail_summary_day: friday\n"
                     "email_summary_time: '18:30'\nschedule:")


def test_a_default_is_not_written_and_a_choice_goes_back_to_it(client, config):
    client.post("/general/save", data={**FORM, **REPORTS})
    assert config.read_text() == CONFIG
    client.post("/general/save", data={**FORM, **REPORTS, "email_when": "failures"})
    assert config.read_text() == CONFIG.replace("schedule:", "email_when: failures\nschedule:")
    client.post("/general/save", data={**FORM, **REPORTS})
    assert yaml.safe_load(config.read_text())["email_when"] == "every_run"


def test_what_means_the_same_stays_as_it_is_written(client, config):
    config.write_text(text := CONFIG + "email_when: weekly   # on Fridays\n"
                                       "email_summary_day: Friday\nemail_summary_time: 8:30\n")
    client.post("/general/save", data={**FORM, **WEEKLY, "email_summary_time": "08:30",
                                       "store_warning_days": "30"})
    assert config.read_text().replace("store_warning_days: 30\n", "") == text
    client.post("/general/save", data={**FORM, **WEEKLY, "email_summary_time": "09:15"})
    assert config.read_text() == text.replace("8:30", "09:15")


def test_a_form_without_the_reports_leaves_them(client, config):
    config.write_text(text := CONFIG + "email_when: failures\n")
    client.post("/general/save", data=FORM)
    assert config.read_text() == text


def test_the_choice_can_be_made_while_email_is_off(client, config):
    page = _page(client.get("/general/"))
    note = re.search(r'id="email-off" data-show-when="email=">(.*?)</p>', page, re.S)[1]
    assert "Email is off: this choice counts once it is on." in note
    client.post("/general/save", data={**FORM, **WEEKLY, "email": ""})
    saved = yaml.safe_load(config.read_text())
    assert saved["email_when"] == "weekly" and "email_sender" not in saved


@pytest.mark.parametrize("changed, message", [
    ({"email_when": "hourly"}, "email_when must be one of"),
    ({"email_summary_day": "someday"}, "email_summary_day must be a day of the week"),
    ({"email_summary_time": "25:00"}, 'email_summary_time must be a time such as "08:00"'),
    ({"email_summary_time": ""}, "Fill in the time of the weekly summary."),
])
def test_a_wrong_choice_is_refused(client, config, changed, message):
    form = {**FORM, **WEEKLY, **changed}
    assert message in client.post("/general/check", data=form).get_json()["errors"][0]
    response = client.post("/general/save", data=form)
    assert response.status_code == 422 and message in _page(response)
    assert config.read_text() == CONFIG


def test_an_empty_time_that_is_not_in_use_is_no_mistake(client, config):
    client.post("/general/save", data={**FORM, **WEEKLY, "email_when": "failures",
                                       "email_summary_day": "monday", "email_summary_time": ""})
    assert config.read_text() == CONFIG.replace("schedule:", "email_when: failures\nschedule:")


def test_a_wrong_choice_in_the_file_can_be_put_right(client, config):
    config.write_text(CONFIG + "email_when: daily\nemail_summary_time: soon\n")
    page = _page(client.get("/general/"))
    assert not re.search(r'name="email_when"[^>]*checked', page)       # none of the three
    form = {**FORM, "email_summary_day": "monday", "email_summary_time": "08:00"}
    assert client.post("/general/save", data=form).status_code == 422   # nothing was chosen
    client.post("/general/save", data={**form, "email_when": "weekly"})
    saved = yaml.safe_load(config.read_text())
    assert (saved["email_when"], saved["email_summary_time"]) == ("weekly", "08:00")


def test_they_are_not_on_the_schedule_page(client, config):
    assert 'name="email_when"' not in _page(client.get("/schedule/"))
    assert 'id="email-reports"' in _page(client.get("/general/"))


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
    assert 'id="email-test"' in page and 'id="notification-test"' in page
    assert "Notifications are off" in page and "It uses the addresses as they were saved." in page
    # They have nothing to do with a machine
    tests = client.get("/connections/").get_data(as_text=True)
    assert "email-btn" not in tests and "notify-btn" not in tests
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
    assert 'id="email-btn"' in page and 'id="notify-btn"' in page  # these need no form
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


def test_a_run_that_the_mail_server_holds_off_leads_to_the_test(client, monkeypatch):
    monkeypatch.setattr("web.routes.schedule._check_mail", lambda app: "no login")
    client.post("/schedule/run-now")
    page = _page(client.get("/schedule/"))
    assert 'href="/general/#email-test"' in page and "Settings → General" in page
