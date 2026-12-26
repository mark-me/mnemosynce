"""A schedule runs only with ``enabled: true``, everywhere it is read.

The scheduler, the monthly check's choice of hour and the configuration editor
read a ``schedule`` section the same way: a cron expression and
``enabled: true`` run, anything else does not, and the editor refuses a
section without ``enabled`` true or false instead of saving one that would
silently not run.
"""

from __future__ import annotations

import pytest
import yaml

from backup_server.config_file import schedule_on, task_cron
from web import monthly_check, scheduler
from web.config_save import config_errors

DAILY = "0 3 * * *"
GLOBAL = "0 1 * * *"


@pytest.mark.parametrize("schedule, on", [
    ({"cron": DAILY, "enabled": True}, True),
    ({"cron": DAILY, "enabled": False}, False),
    ({"cron": DAILY}, False),                       # without enabled: off
    ({"cron": DAILY, "enabled": "false"}, False),   # a string is not true
    ({"cron": DAILY, "enabled": "yes"}, False),
    ({"cron": "", "enabled": True}, False),
    ({"enabled": True}, False),
    (None, False),
    ("0 3 * * *", False),
])
def test_a_schedule_runs_only_with_a_cron_and_enabled_true(schedule, on):
    assert schedule_on(schedule) is on


@pytest.mark.parametrize("task, global_schedule, cron", [
    ({"name": "t"}, {"cron": GLOBAL, "enabled": True}, GLOBAL),
    ({"name": "t"}, {"cron": GLOBAL, "enabled": False}, None),
    ({"name": "t"}, {"cron": GLOBAL}, None),
    ({"name": "t"}, None, None),
    ({"name": "t", "schedule": None}, {"cron": GLOBAL, "enabled": True}, GLOBAL),
    ({"name": "t", "schedule": {"cron": DAILY, "enabled": True}},
     {"cron": GLOBAL, "enabled": True}, DAILY),
    # A schedule of its own that is off does not fall back to the global one
    ({"name": "t", "schedule": {"cron": DAILY, "enabled": False}},
     {"cron": GLOBAL, "enabled": True}, None),
    ({"name": "t", "schedule": {"cron": DAILY}}, {"cron": GLOBAL, "enabled": True}, None),
])
def test_a_task_runs_at_its_own_schedule_or_else_the_global_one(task, global_schedule, cron):
    assert task_cron(task, global_schedule) == cron


def _write_config(app, schedule, tasks) -> None:
    app.config["CONFIG_PATH"].write_text(yaml.dump({"schedule": schedule, "tasks": tasks}))


def test_the_scheduler_and_the_monthly_check_agree_on_which_tasks_run(app):
    _write_config(app, {"cron": GLOBAL, "enabled": True}, [
        {"name": "inherits", "dir_source": "/a"},
        {"name": "own", "dir_source": "/b", "schedule": {"cron": DAILY, "enabled": True}},
        {"name": "off", "dir_source": "/c", "schedule": {"cron": "0 5 * * *", "enabled": False}},
        {"name": "no-enabled", "dir_source": "/d", "schedule": {"cron": "0 4 * * *"}},
    ])
    schedules = scheduler._load_task_schedules(app)
    assert schedules == {"inherits": GLOBAL, "own": DAILY}
    config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    assert sorted(monthly_check._crons(config)) == sorted(schedules.values())


def _config(schedule: dict | None = None, task_schedule: dict | None = None) -> str:
    task = {"name": "photos", "dir_source": "/photos"}
    if task_schedule is not None:
        task["schedule"] = task_schedule
    config = {"dir_backup_local": "/backups", "dir_backup_remote": "backup@nas:/backups",
              "email_sender": "me@example.com", "email_report": "me@example.com",
              "tasks": [task]}
    if schedule is not None:
        config["schedule"] = schedule
    return yaml.dump(config)


@pytest.mark.parametrize("enabled", [True, False])
def test_the_editor_takes_a_schedule_with_enabled(enabled):
    assert config_errors(_config({"cron": GLOBAL, "enabled": enabled})) == []
    assert config_errors(_config(task_schedule={"cron": DAILY, "enabled": enabled})) == []


@pytest.mark.parametrize("schedule", [{"cron": DAILY}, {"cron": DAILY, "enabled": "false"}])
def test_the_editor_refuses_a_schedule_without_enabled(schedule):
    (error,) = config_errors(_config(schedule))
    assert error.startswith("The global schedule needs enabled: true")
    (error,) = config_errors(_config(task_schedule=schedule))
    assert "photos" in error and "needs enabled: true" in error
