"""The tasks step of the setup wizard, with the task form (#257)."""

import html
import json
import sqlite3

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
    # Asked elsewhere, or only for a database that was found
    assert "schedule_kind" not in page
    assert '<div class="card shadow-sm mb-3" hidden>' in page.split('id="before-blocks"')[0]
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


DUMP = {"before_kind": "dump", "dump_kind": "sqlite", "dump_file": "/data/photos/a.db"}


def test_a_dump_that_was_filled_in_is_saved_and_shown_again(client, config):
    client.post("/setup/tasks/save", data={**FORM, **DUMP})
    assert _tasks(config)[0]["before_backup"] == {"sqlite": {"file": "/data/photos/a.db"}}
    page = _page(client.get("/setup/tasks/photos/edit"))
    assert 'value="/data/photos/a.db"' in page
    assert '<div class="card shadow-sm mb-3" hidden>' not in page
    refused = client.post("/setup/tasks/save", data={
        **FORM, "source_path": "", "before_kind": "command", "before_command": "one",
        **{f"{name}_2": value for name, value in DUMP.items()}})
    assert refused.status_code == 422
    assert ">one</textarea>" in _page(refused) and 'name="dump_file_2"' in _page(refused)
    client.post("/setup/tasks/save", data={**FORM, "old_name": "photos", "before_kind": "none"})
    assert "before_backup" not in _tasks(config)[0]


def _look(client, **changed):
    return client.post("/setup/tasks/look", data={**FORM, **changed}).json


def test_only_a_find_is_shown(client, config, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    assert _look(client, source_path=str(source)) is None
    with sqlite3.connect(source / "a.db") as db:
        db.execute("CREATE TABLE t (a)")
    (found,) = _look(client, source_path=str(source))["found"]
    assert found["use"]["before"]["dump_file"] == str(source / "a.db")
    assert _look(client, source_path=str(tmp_path / "gone"))["says"]


def test_a_machine_is_looked_at_after_its_test_passed(app, client, config, pc):
    data = {"source_kind": "remote", "source_login": "me@pc", "source_path": f"{pc.home}/data"}
    (pc.home / "data").mkdir()
    with sqlite3.connect(pc.home / "data/a.db") as db:
        db.execute("CREATE TABLE t (a)")
    client.post("/setup/tasks/save", data={**FORM, **data})
    assert _look(client, **data) is None
    assert client.post("/setup/tasks/photos/look").json is None
    assert not pc.calls("ssh")
    with app.app_context():
        setup_state.mark_connection_tested("me@pc")
    assert len(_look(client, **data)["found"]) == 1
    assert len(client.post("/setup/tasks/photos/look").json["found"]) == 1
    assert client.post("/setup/tasks/nothing/look").status_code == 404


def test_the_connections_step_leads_to_the_task_and_back(client, config):
    client.post("/setup/tasks/save", data={**FORM, "source_kind": "remote",
                                           "source_login": "me@pc", "source_path": "/data"})
    page = _page(client.get("/setup/connections"))
    assert page.count("data-tasks=") == 1, "the store has no task there"
    edit = "/setup/tasks/photos/edit?next=setup.step_connections"
    assert f'"edit": "{edit}"' in page
    form = _page(client.get(edit))
    assert 'href="/setup/connections" class="btn btn-outline-secondary"' in form
    save = "/setup/tasks/save?next=setup.step_connections"
    assert f'action="{save}"' in form
    assert client.post(save, data={**FORM, "old_name": "photos"}).headers["Location"] \
        == "/setup/connections"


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
