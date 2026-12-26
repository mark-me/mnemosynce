"""The bar at the top of the setup wizard (#318): it marks the step on the page, whatever is
done, and shows of each step whether it is.
"""

import re

import pytest
import yaml

STEPS = {"stores": "Stores and email", "tasks": "Tasks", "ssh-keys": "SSH Keys",
         "connections": "Connections", "schedule": "Schedule"}
STORES = {"dir_backup_local": "/srv/backups", "dir_backup_remote": "me@nas:/backups",
          "email_sender": "a@example.com", "email_report": "b@example.com"}
TASKS = [{"name": "photos", "dir_source": "me@pc:/photos"}]


def _write(app, config: dict) -> None:
    app.config["CONFIG_PATH"].write_text(yaml.dump(config))


def _bar(client, address: str) -> tuple[list[str], list[str], list[str]]:
    """The steps in the bar, the ones marked as the page's own, and the ones that are done."""
    response = client.get(f"/setup/{address}")
    assert response.status_code == 200
    bar = response.get_data(as_text=True).split('class="wizard-stepper')[1].split("</ol>")[0]
    names, here, done = [], [], []
    for item in re.findall(r'<li class="wz-step".*?</li>', bar, re.S):
        name = re.search(r'wz-label \w+">([^<]+)', item)[1]
        names.append(name)
        if 'aria-current="step"' in item:
            here.append(name)
            assert "wz-bubble active" in item
        if "bi-check-lg" in item:
            done.append(name)
            assert ", done</span>" in item
    return names, here, done


@pytest.mark.parametrize("address", STEPS)
def test_the_bar_marks_the_step_on_the_page(app, client, address):
    """Also one that is done, and one after a step that is not: no connection is tested here."""
    _write(app, {**STORES, "tasks": TASKS, "schedule": {"cron": "0 3 * * *", "enabled": True}})
    names, here, done = _bar(client, address)
    assert names == list(STEPS.values())
    assert here == [STEPS[address]]
    assert done == ["Stores and email", "Tasks", "Schedule"]


@pytest.mark.parametrize("address", ["tasks/new", "tasks/photos/edit", "config"])
def test_a_page_of_a_task_belongs_to_the_tasks(app, client, address):
    _write(app, {**STORES, "tasks": TASKS})
    assert _bar(client, address)[1] == ["Tasks"]


def test_the_editor_belongs_to_the_stores_while_there_are_none(client):
    assert _bar(client, "config") == (["Stores and email", "Tasks", "Schedule"],
                                      ["Stores and email"], [])


def test_the_steps_that_are_skipped_are_not_in_the_bar(app, client):
    _write(app, {**STORES, "dir_backup_remote": "/mnt/usb",
                 "tasks": [{"name": "photos", "dir_source": "/photos"}]})
    assert _bar(client, "schedule") == (["Stores and email", "Tasks", "Schedule"],
                                        ["Schedule"], ["Stores and email", "Tasks"])
