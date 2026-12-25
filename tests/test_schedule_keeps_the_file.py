"""The Schedule page changes only the schedule in backup_config.yml (#261)."""

import html

import pytest
import yaml

from web import config_history as history
from web.config_text import TaskNotFound, set_settings
from web.scheduler import remove_schedule, save_email_settings, save_schedule
from web.task_form import FIELDS

CONFIG = """\
# My backups
dir_backup_local: /backups
dir_backup_remote: "backup@nas:/volume1"   # upstairs

# --- When ---
schedule:
  # at night
  cron: "0 4 * * *"   # after the dump
  enabled: true
my_own_field: [1,   2]

# --- What ---
tasks:
    # photos first
    -   name: photos
        dir_source: /data/photos
        excludes:
          - "*.tmp"   # leftovers

    # the laptop
    -   name: docs
        dir_source: jan@pc:/docs
        schedule: {cron: "0 5 * * *", enabled: true}   # when it is on
"""
NIGHT = {"cron": "30 2 * * 1,3", "enabled": True}


@pytest.fixture
def config(app):
    path = app.config["CONFIG_PATH"]
    path.write_text(CONFIG)
    return path


def test_the_global_schedule_changes_and_nothing_else(app, config):
    save_schedule(app, NIGHT)
    assert config.read_text() == CONFIG.replace('"0 4 * * *"', "30 2 * * 1,3")
    save_schedule(app, {**NIGHT, "enabled": False})
    assert config.read_text() == CONFIG.replace('"0 4 * * *"', "30 2 * * 1,3").replace(
        "  enabled: true\nmy_own", "  enabled: false\nmy_own")
    assert history.versions(config)[0]["source"] == "schedule"


def test_the_global_schedule_is_removed_and_set_again(app, config):
    remove_schedule(app)
    without = CONFIG.replace("""schedule:
  # at night
  cron: "0 4 * * *"   # after the dump
  enabled: true
""", "")
    assert config.read_text() == without
    save_schedule(app, NIGHT)
    assert config.read_text() == without.replace(
        "# upstairs\n", "# upstairs\nschedule:\n  cron: 30 2 * * 1,3\n  enabled: true\n")


def test_the_schedule_of_a_task(app, config):
    save_schedule(app, NIGHT, task_name="photos")
    save_schedule(app, NIGHT, task_name="docs")
    changed = CONFIG.replace("""leftovers
""", """leftovers
        schedule:
          cron: 30 2 * * 1,3
          enabled: true
""")
    assert config.read_text() == changed.replace(
        '{cron: "0 5 * * *", enabled: true}', "{cron: '30 2 * * 1,3', enabled: true}")
    remove_schedule(app, task_name="photos")
    remove_schedule(app, task_name="docs")
    assert config.read_text() == CONFIG.replace(
        '        schedule: {cron: "0 5 * * *", enabled: true}   # when it is on\n', "")


def test_when_reports_are_emailed(app, config):
    assert save_email_settings(app, "weekly", "friday", "18:30") == []
    assert config.read_text() == CONFIG.replace(
        "# upstairs\n", "# upstairs\nemail_when: weekly\nemail_summary_day: friday\n"
                         "email_summary_time: '18:30'\n")


@pytest.mark.parametrize("address, form", [
    ("/schedule/save", {"cron": "0 3 * * *", "enabled": "on"}),
    ("/schedule/save", {"cron": "0 3 * * *", "task_name": "photos"}),
    ("/schedule/email", {"email_when": "failures", "email_summary_day": "monday",
                         "email_summary_time": "08:00"}),
    ("/schedule/remove", {}),
])
def test_a_file_that_is_not_yaml_stays_as_it_is_and_the_page_says_so(
        client, config, address, form):
    config.write_text(broken := "dir_backup_local: /b\ntasks:\n  - name: [a\nx: 1\n")
    client.post(address, data=form)
    assert config.read_text() == broken
    with client.session_transaction() as session:
        (kind, message), = session["_flashes"]
    assert kind == "danger"
    assert "YAML syntax error on line 4" in message and 'href="/config/?line=4"' in message


def test_a_task_that_is_gone_is_told(app, client, config):
    with pytest.raises(TaskNotFound):
        save_schedule(app, NIGHT, task_name="music")
    client.post("/schedule/save", data={"cron": "0 3 * * *", "task_name": "<b>music"})
    client.post("/schedule/remove", data={"task_name": "music"})
    with client.session_transaction() as session:
        messages = [str(message) for _kind, message in session["_flashes"]]
    assert "<b>" not in messages[0] and "There is no task '<b>music'" in html.unescape(messages[0])
    assert messages[1].startswith("There is no task")
    assert config.read_text() == CONFIG


@pytest.mark.parametrize("text", [
    "tasks: [{name: a, dir_source: /x}]   # one line\n",
    "tasks:\n  - {name: a, dir_source: /x}   # one line\n",
    "tasks:\n- dir_source: /x\n  name: a   # last\n",
    "tasks:\n- schedule:\n    cron: 0 1 * * *\n    enabled: false\n  name: a   # last\n",
    "tasks:\n- name: a   # first\n  schedule:\n  dir_source: /x",
    "tasks:\n- name: a   # first\n  before_backup: |\n    one\n    # two\n\n  dir_source: /x\n",
    "base: &night {cron: 0 1 * * *, enabled: true}   # shared\n"
    "tasks:\n- name: a\n  schedule: *night\n",
])
def test_every_way_to_write_a_task_takes_a_schedule_and_loses_it_again(text):
    before = yaml.safe_load(text)
    order = FIELDS
    with_schedule = set_settings(text, {"schedule": NIGHT}, order, "a")
    task = yaml.safe_load(with_schedule)["tasks"][0]
    assert task == {**before["tasks"][0], "schedule": NIGHT}
    assert "#" in with_schedule
    without = yaml.safe_load(set_settings(with_schedule, {"schedule": None}, order, "a"))
    del task["schedule"]
    assert without == {**before, "tasks": [task]}


def test_a_field_of_ones_own_in_the_schedule_stays():
    text = "schedule:\n  why: night\n  cron: 0 1 * * *\n"
    assert set_settings(text, {"schedule": NIGHT}, ("schedule",)) == \
        "schedule:\n  why: night\n  cron: 30 2 * * 1,3\n  enabled: true\n"
