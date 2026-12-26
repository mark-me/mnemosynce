"""The tasks step of the setup wizard, with the task form (#257)."""

import html
import json

import pytest
import yaml

from web import config_history as history
from web import settings_form, setup_state

START = settings_form.apply_setup("", {
    "dir_backup_local": "/mnt/backup", "dir_backup_remote": "backup@nas:/volume1/backups",
    "email_sender": None, "email_report": None, "email_admin": None})
FORM = {"old_name": "", "name": "photos", "source_kind": "local", "source_login": "",
        "source_path": "/data/photos", "excludes": "*.tmp\ncache/"}


@pytest.fixture
def config(app, tmp_path, monkeypatch):
    path = tmp_path / "new" / "backup_config.yml"
    path.parent.mkdir()
    path.write_text(START)
    monkeypatch.setitem(app.config, "CONFIG_PATH", path)
    monkeypatch.setitem(app.config, "DB_PATH", tmp_path / "log.db")
    monkeypatch.setitem(app.config, "SSH_KEY_DIR", tmp_path / "ssh")
    return path


def _page(response) -> str:
    return html.unescape(response.get_data(as_text=True))


def _tasks(config) -> list[dict]:
    return yaml.safe_load(config.read_text())["tasks"]


def test_the_step_starts_with_the_form_of_the_first_task(client, config):
    assert client.get("/setup/").headers["Location"] == "/setup/tasks"
    page = _page(client.get("/setup/tasks"))
    assert "The first task" in page and 'id="source-path"' in page and 'id="excludes"' in page
    # Asked elsewhere, or later
    assert "schedule_kind" not in page and "before_kind" not in page
    assert 'href="/setup/config"' in page


def test_a_task_is_added_and_then_another(client, config):
    response = client.post("/setup/tasks/save", data=FORM)
    assert response.headers["Location"] == "/setup/tasks"
    page = _page(client.get("/setup/tasks"))
    assert "Task 'photos' saved." in page and "Add another task" in page
    assert 'href="/setup/ssh-keys" class="btn btn-primary' in page          # Next
    assert "Add a task" in _page(client.get("/setup/tasks/new"))
    client.post("/setup/tasks/save", data={**FORM, "name": "docs", "source_kind": "remote",
                                           "source_login": "jan@pc", "source_path": "/home/jan",
                                           "excludes": ""})
    assert _tasks(config) == [
        {"name": "photos", "dir_source": "/data/photos", "excludes": ["*.tmp", "cache/"]},
        {"name": "docs", "dir_source": "jan@pc:/home/jan"}]
    assert history.versions(config)[0]["source"] == "setup"


def test_the_file_reads_well_when_the_wizard_is_done(client, config):
    """A comment per part, each still above its own part."""
    client.post("/setup/tasks/save", data=FORM)
    client.post("/schedule/save", data={"cron": "0 2 * * *", "enabled": "on"})
    assert config.read_text() == """\
# Mnemosynce configuration

# Where the snapshots go: on this server, and their second copy
dir_backup_local: /mnt/backup
dir_backup_remote: backup@nas:/volume1/backups

# Who the emails are from (email_sender) and who gets the reports
# (email_report). Without these addresses no email is sent

# When the backups run, for every task without a schedule of its own
schedule:
  cron: 0 2 * * *
  enabled: true

# What to back up: each task has a name and a source
tasks:
- name: photos
  dir_source: /data/photos
  excludes:
  - "*.tmp"
  - cache/
"""


def test_editing_leaves_the_fields_the_step_does_not_show(client, config):
    config.write_text(START.replace("tasks: []", """tasks:
  - name: photos
    dir_source: /data/photos  # the big disk
    before_backup: make-dump
    schedule: {cron: "0 5 * * *", enabled: true}"""))
    before = _tasks(config)[0]
    page = _page(client.get("/setup/tasks/photos/edit"))
    assert 'value="/data/photos"' in page and 'name="old_name" value="photos"' in page
    client.post("/setup/tasks/save", data={**FORM, "old_name": "photos", "name": "pictures",
                                           "excludes": ""})
    assert _tasks(config) == [{**before, "name": "pictures"}]
    assert "# the big disk" in config.read_text()


@pytest.mark.parametrize("changed, message", [
    ({"name": " "}, "Fill in a name for the task."),
    ({"source_path": ""}, "Fill in the folder to back up."),
    ({"source_kind": "remote"}, "Fill in the login and the machine of the source."),
])
def test_what_is_missing_is_said_by_a_save_only(client, config, changed, message):
    data = {**FORM, **changed}
    assert client.post("/setup/tasks/check", data=data).json == {
        "errors": [], "notes": [], "next_runs": []}
    response = client.post("/setup/tasks/save", data=data)
    page = _page(response)
    assert response.status_code == 422 and message in page[page.index('id="form-errors"'):]
    assert "*.tmp\ncache/" in page and config.read_text() == START


def test_a_name_used_twice_is_refused(client, config):
    client.post("/setup/tasks/save", data=FORM)
    assert "photos" in client.post("/setup/tasks/check", data=FORM).json["errors"][0]
    assert client.post("/setup/tasks/save", data=FORM).status_code == 422
    assert len(_tasks(config)) == 1


def test_a_folder_that_is_not_there_is_told(client, config):
    notes = client.post("/setup/tasks/check", data=FORM).json["notes"]
    assert "/data/photos" in notes[0]["text"]


def test_a_task_that_is_not_there(client, config):
    assert client.get("/setup/tasks/nothing/edit").status_code == 404


@pytest.mark.parametrize("text, where", [
    (None, "/setup/stores"),                                        # the stores come first
    ("tasks: [\n", "/setup/stores"),                                # which opens the editor
    (START.replace("tasks: []", "tasks: [{name: photos}]"), "/setup/config"),
])
def test_what_the_form_cannot_be_used_for(client, config, text, where):
    if text is None:
        config.unlink()
    else:
        config.write_text(text)
    for path in ("/setup/tasks", "/setup/tasks/new", "/setup/tasks/photos/edit"):
        assert client.get(path).headers["Location"] == where
    assert client.post("/setup/tasks/save", data=FORM).headers["Location"] == where


def test_a_local_setup_is_finished_after_the_schedule(app, client, config):
    config.write_text(START.replace("backup@nas:", ""))
    client.post("/setup/tasks/save", data=FORM)
    assert client.get("/setup/").headers["Location"] == "/setup/schedule"
    client.post("/schedule/save", data={"cron": "0 2 * * *", "enabled": "on"})
    assert setup_state.is_setup_complete(app)
    assert json.loads(config.with_name("setup_state.json").read_text())["complete"] is True
