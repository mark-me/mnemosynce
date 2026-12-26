"""The first step of the setup wizard: the stores and email with a form (#256)."""

import html
import json
import re

import pytest
import yaml

from web import config_history as history
from web import scheduler, settings_form, setup_state

FORM = {"local_path": "/mnt/backup", "remote_kind": "remote", "remote_login": "backup@nas",
        "remote_path": "/volume1/backups", "email": "on", "email_sender": "me@example.com",
        "email_report": "you@example.com", "email_admin": ""}
WRITTEN = """\
# Mnemosynce configuration

# Where the snapshots go: on this server, and their second copy
dir_backup_local: /mnt/backup
dir_backup_remote: backup@nas:/volume1/backups

# Who the emails are from (email_sender) and who gets the reports
# (email_report). Without these addresses no email is sent
email_sender: me@example.com
email_report: you@example.com

# When the backups run, for every task without a schedule of its own
schedule:

# What to back up: each task has a name and a source
tasks: []
"""
TASK = "  - name: photos\n    dir_source: /photos\n"


@pytest.fixture
def config(app, tmp_path, monkeypatch):
    path = tmp_path / "new" / "backup_config.yml"
    path.parent.mkdir()
    monkeypatch.setitem(app.config, "CONFIG_PATH", path)
    monkeypatch.setitem(app.config, "DB_PATH", tmp_path / "log.db")
    monkeypatch.setitem(app.config, "SSH_KEY_DIR", tmp_path / "ssh")
    return path


def _page(response) -> str:
    return html.unescape(response.get_data(as_text=True))


def _finished(config, value=None):
    state = config.with_name("setup_state.json")
    if value is not None:
        state.write_text(json.dumps({"complete": value, "tested_hosts": []}))
    return json.loads(state.read_text())["complete"]


# --- a new server ---------------------------------------------------------------


def test_the_first_step_is_an_empty_form(client, config):
    assert client.get("/setup/").headers["Location"] == "/setup/stores"
    page = _page(client.get("/setup/stores"))
    assert 'id="local-path"' in page and 'name="remote_path"' in page
    assert re.search(r'id="email"[^>]*checked', page)
    assert 'id="import-choice"' in page
    assert 'href="/setup/config"' in page and "Write the YAML yourself" in page
    assert "store_warning_days" not in page and "form-errors" not in page


def test_saving_writes_a_file_with_a_comment_per_part(client, config):
    response = client.post("/setup/stores", data=FORM)
    assert response.headers["Location"] == "/setup/"
    assert config.read_text() == WRITTEN
    assert history.versions(config)[0]["source"] == "setup"
    assert client.get("/setup/").headers["Location"] == "/setup/tasks"


def test_a_file_without_email(client, config):
    client.post("/setup/stores", data={**FORM, "email": ""})
    assert "@example.com" not in config.read_text()
    assert "email_sender" not in yaml.safe_load(config.read_text())
    assert not re.search(r'id="email"[^>]*checked', _page(client.get("/setup/stores")))


def test_coming_back_loses_nothing(client, config):
    client.post("/setup/stores", data=FORM)
    page = _page(client.get("/setup/stores"))
    for value in ("/mnt/backup", "backup@nas", "/volume1/backups", "you@example.com"):
        assert f'value="{value}"' in page
    assert 'id="start-choice"' not in page
    client.post("/setup/stores", data=FORM)
    assert config.read_text() == WRITTEN


@pytest.mark.parametrize("changed, message", [
    ({"local_path": " "}, "Fill in the folder of the local store."),
    ({"remote_path": ""}, "Fill in the folder of the remote store."),
    ({"remote_login": ""}, "Fill in the login and the machine of the remote store."),
    ({"email_sender": "", "email_report": ""}, "Fill in who the emails are from"),
    ({"email_report": ""}, "email_report"),
])
def test_what_is_missing_is_said_and_nothing_is_written(client, config, changed, message):
    response = client.post("/setup/stores", data={**FORM, **changed})
    assert response.status_code == 422 and not config.exists()
    page = _page(response)
    assert message in page[page.index('id="form-errors"'):]
    assert "data-check-later" in page
    assert all(f'value="{value}"' in page for value in {**FORM, **changed}.values()
               if value.strip() and value != "remote")


def test_all_that_is_missing_is_said_at_once(client, config):
    page = _page(client.post("/setup/stores", data={"remote_kind": "local", "email": "on"}))
    assert page[page.index('id="form-errors"'):].count('<li class="small">') == 3


def test_the_check_is_silent_until_the_form_is_filled_in(client, config):
    check = lambda **changed: client.post("/setup/stores/check", data={**FORM, **changed}).json  # noqa: E731
    silent = {"errors": [], "notes": [], "next_runs": []}
    assert check(local_path="") == check(email_report="") == silent
    assert any("/mnt/backup" in note["text"] for note in check()["notes"])
    assert not config.exists()
    config.write_text("tasks:\n" + TASK + TASK)
    assert "photos" in check()["errors"][0]


# --- a configuration that is there ----------------------------------------------


def test_the_rest_of_a_configuration_stays(client, config):
    config.write_text("# mine\ndir_backup_local: /old  # disk\nmonthly_check: false\n"
                      "store_warning_days: 30\ntasks:\n" + TASK)
    client.post("/setup/stores", data=FORM)
    text = config.read_text()
    assert text.startswith("# mine\ndir_backup_local: /mnt/backup  # disk\n")
    assert "monthly_check: false\nstore_warning_days: 30\ntasks:\n" + TASK in text


def test_a_file_of_comments_keeps_them(client, config):
    config.write_text("# to do\n")
    client.post("/setup/stores", data=FORM)
    assert config.read_text() == "# to do\n\n" + WRITTEN


def test_a_configuration_without_the_tasks_gets_an_empty_list(client, config):
    config.write_text("dir_backup_local: /mnt/backup\ntasks:\n")
    client.post("/setup/stores", data=FORM)
    assert yaml.safe_load(config.read_text())["tasks"] == []


@pytest.mark.parametrize("text, line", [("tasks: [\nx: y: z\n", True), ("- a list\n", False)])
def test_a_file_that_cannot_be_read_opens_in_the_editor(client, config, text, line):
    config.write_text(text)
    assert client.get("/setup/").headers["Location"] == "/setup/stores"
    where = client.get("/setup/stores").headers["Location"]
    assert where.startswith("/setup/config") and ("line=" in where) is line
    page = _page(client.get(where))
    assert "This is not right yet:" in page and text in page
    assert client.post("/setup/stores", data=FORM).headers["Location"] == where
    assert client.post("/setup/stores/check", data=FORM).json["errors"]
    assert config.read_text() == text


# --- the YAML editor ---------------------------------------------------


def test_the_editor_shows_an_example_of_a_task_that_is_not_saved(client, config):
    client.post("/setup/stores", data=FORM)
    page = _page(client.get("/setup/config"))
    text = re.search(r"<textarea[^>]*>(.*?)</textarea>", page, re.S).group(1)
    assert yaml.safe_load(text)["tasks"][0]["name"] == "MyBackup"
    assert text.startswith(WRITTEN.removesuffix("tasks: []\n"))
    assert config.read_text() == WRITTEN
    assert "Next" not in page
    client.post("/config/?next=setup.step_config", data={"raw_yaml": text})
    assert "Next" in _page(client.get("/setup/config"))
    assert client.get("/setup/").headers["Location"] == "/setup/ssh-keys"


def test_who_writes_the_yaml_gets_the_whole_example(client, config):
    page = _page(client.get("/setup/config"))
    assert "dir_backup_local: /mnt/backup/local" in page and "before_backup" in page


# --- not finished without a task ------------------------------------------------


def test_setup_is_not_finished_without_a_task(app, client, config):
    client.post("/setup/stores", data=FORM)
    page = _page(client.get("/setup/schedule"))
    assert "There is no task yet" in page and "Finish setup anyway" not in page
    assert client.post("/setup/complete").headers["Location"] == "/setup/"
    assert not setup_state.was_finished(app)
    assert not setup_state.is_setup_complete(app)


def test_no_backup_runs_and_nobody_is_warned_without_a_task(app, client, config, monkeypatch):
    client.post("/setup/stores", data=FORM)
    client.post("/schedule/save", data={"cron": "0 4 * * *", "enabled": "on"})
    assert yaml.safe_load(config.read_text())["schedule"]["enabled"] is True
    assert scheduler._load_task_schedules(app) == {}
    told = []
    monkeypatch.setattr("backup_server.config_problem.read_and_tell", lambda *a: told.append(a))
    scheduler.tell_config_problem(app)
    assert told == []
    assert not setup_state.is_setup_complete(app)


def test_a_lost_configuration_starts_the_setup_again(app, client, config):
    """Setup was finished, the file is gone: the wizard goes on after its first step."""
    _finished(config, True)
    client.post("/setup/stores", data=FORM)
    assert _finished(config) is False
    assert client.get("/setup/").headers["Location"] == "/setup/tasks"


def test_a_finished_setup_stays_finished_without_its_last_task(app, client, config):
    config.write_text(WRITTEN)
    _finished(config, True)
    assert setup_state.is_setup_complete(app)
    client.post("/setup/stores", data=FORM)
    assert _finished(config) is True


def test_another_store_after_a_finished_setup_is_confirmed(client, config):
    """The wizard came back for a missing setting: there can be snapshots."""
    config.write_text("dir_backup_local: /old\ntasks:\n" + TASK)
    _finished(config, True)
    response = client.post("/setup/stores", data=FORM)
    page = _page(response)
    assert response.status_code == 422 and "The snapshots stay in /old" in page
    assert 'href="/setup/stores" class="btn btn-outline-secondary">Cancel' in page
    confirmed = {**FORM, "confirmed": "/mnt/backup | backup@nas:/volume1/backups"}
    assert client.post("/setup/stores", data=confirmed).status_code == 302
    assert "dir_backup_local: /mnt/backup" in config.read_text()


def test_another_store_before_that_is_not(client, config):
    client.post("/setup/stores", data=FORM)
    changed = {**FORM, "local_path": "/mnt/other"}
    notes = client.post("/setup/stores/check", data=changed).json["notes"]
    assert not any("The snapshots stay in" in note["text"] for note in notes)
    assert client.post("/setup/stores", data=changed).status_code == 302


def test_the_settings_of_the_first_step_are_those_of_the_general_page():
    assert set(settings_form.SETUP_FIELDS) < set(settings_form.FIELDS)
