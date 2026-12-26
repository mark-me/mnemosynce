"""The Schedule page: the global schedule, every task once, and the way to the task form (#291)."""

import html
import re

import pytest
import yaml

from tests.test_schedule_keeps_the_file import CONFIG
from web import scheduler

OFF = """\
    -   name: music
        dir_source: /data/music
        schedule: {cron: "15 6 * * 2", enabled: false}   # not now
"""
TO_THE_FORM = "/tasks/{}/edit?next=schedule.index#schedule"


@pytest.fixture
def config(app):
    path = app.config["CONFIG_PATH"]
    path.write_text(CONFIG + OFF)
    scheduler.refresh_jobs(app)
    return path


def _page(client, address="/schedule/") -> str:
    return html.unescape(client.get(address).get_data(as_text=True))


def _rows(client) -> dict[str, str]:
    """The row of each task in the table, by name; fails when a task is there twice."""
    table = re.search(r'<table[^>]*id="task-schedules".*?</table>', _page(client), re.S)[0]
    rows = re.findall(r"<tr>(.*?)</tr>", table.split("<tbody>")[1], re.S)
    found = {re.search(r"<td[^>]*>(.*?)</td>", row, re.S)[1]: row for row in rows}
    assert len(found) == len(rows)
    return found


def _words(row: str) -> str:
    return " ".join(re.sub(r"<[^>]*>", " ", row).split())


def _form(client, name: str) -> dict:
    """What the browser posts of the task form as it opens from the Schedule page."""
    page = _page(client, TO_THE_FORM.format(name).split("#")[0])
    form = page[page.index('id="task-form"'):page.index("</form>", page.index('id="task-form"'))]
    values = {}
    for tag in re.findall(r"<input[^>]*>", form):
        given = dict(re.findall(r'(\w+)="([^"]*)"', tag))
        if given.get("type") != "radio" or " checked" in tag:
            values[given["name"]] = given.get("value", "")
    values["excludes"] = re.search(r'name="excludes"[^>]*>(.*?)</textarea>', form, re.S)[1]
    return values


def _save(client, name: str, **changed):
    return client.post("/tasks/save?next=schedule.index", data={**_form(client, name), **changed})


# --- the table ----------------------------------------------------------------------


def test_every_task_is_there_once_with_its_schedule_and_next_run(client, config):
    rows = _rows(client)
    assert list(rows) == ["photos", "docs", "music"]
    assert re.match(r"photos 0 4 \* \* \* global schedule .* 04:00", _words(rows["photos"]))
    assert re.match(r"docs 0 5 \* \* \* own schedule .*[\d-]{10} 05:00", _words(rows["docs"]))
    assert _words(rows["music"]).startswith("music Not scheduled —")
    for name, row in rows.items():
        assert TO_THE_FORM.format(name) in row and f"Edit the schedule of {name}" in row


@pytest.mark.parametrize("change", [
    {"schedule": None}, {"schedule": {"cron": "0 4 * * *", "enabled": False}}])
def test_without_a_global_schedule_only_tasks_with_their_own_run(app, client, config, change):
    config.write_text(yaml.dump({**yaml.safe_load(config.read_text()), **change}))
    scheduler.refresh_jobs(app)
    rows = _rows(client)
    assert _words(rows["photos"]).startswith("photos Not scheduled —")
    assert "0 5 * * *" in rows["docs"]


def test_the_tasks_page_says_the_same(client, config):
    page = _page(client, "/tasks/")
    assert "Global: 0 4 * * *" in page and "Own: 0 5 * * *" in page and "Not scheduled" in page


def test_the_page_has_one_form_for_a_schedule_and_the_button_to_run(client, config):
    page = _page(client)
    assert re.findall(r'action="(/schedule/[^"]*)"', page) == [
        "/schedule/run-now", "/schedule/save", "/schedule/remove"]
    assert "Special characters" not in page
    assert "/user/scheduling/#cron-expression-reference" in page
    assert page.count('href="https://crontab.guru"') == 1


# --- what the cards did, in the task form -------------------------------------------


def test_the_form_opens_at_the_schedule_and_leads_back(client, config):
    page = _page(client, TO_THE_FORM.format("docs").split("#")[0])
    assert 'id="schedule"' in page
    assert 'action="/tasks/save?next=schedule.index"' in page
    assert page.count('href="/schedule/" class="btn') == 2      # back, and Cancel
    assert "#cron-expression-reference" in page
    assert page.count('href="https://crontab.guru"') == 1


def test_the_form_from_the_tasks_page_leads_back_there(client, config):
    page = _page(client, "/tasks/docs/edit")
    assert 'action="/tasks/save"' in page and page.count('href="/tasks/" class="btn') == 2
    data = _form(client, "docs")
    assert client.post("/tasks/save", data=data).location == "/tasks/"
    assert client.post("/tasks/save?next=https://evil.example/", data=data).location == "/tasks/"


def test_a_task_gets_its_own_schedule_and_loses_it_again(client, config):
    """The same change to the file as the cards of this page made."""
    before = config.read_text()
    night = {"schedule_kind": "own", "cron": "30 2 * * 1,3"}
    assert _save(client, "photos", **night).location == "/schedule/"
    _save(client, "docs", **night)
    changed = before.replace("leftovers\n", """leftovers
        schedule:
          cron: 30 2 * * 1,3
          enabled: true
""")
    assert config.read_text() == changed.replace(
        '{cron: "0 5 * * *", enabled: true}', "{cron: '30 2 * * 1,3', enabled: true}")
    assert "30 2 * * 1,3" in _rows(client)["photos"]
    _save(client, "photos", schedule_kind="global")
    assert "0 4 * * *" in _rows(client)["photos"]
    _save(client, "docs", schedule_kind="global")
    assert config.read_text() == before.replace(
        '        schedule: {cron: "0 5 * * *", enabled: true}   # when it is on\n', "")


def test_a_schedule_that_is_switched_off_comes_back_as_it_was(client, config):
    before = config.read_text()
    assert _save(client, "docs", schedule_kind="none").location == "/schedule/"
    assert config.read_text() == before.replace(
        '"0 5 * * *", enabled: true', '0 5 * * *, enabled: false')
    assert "Not scheduled" in _rows(client)["docs"]
    assert scheduler.get_scheduler().get_job("backup_task_docs") is None
    _save(client, "docs", schedule_kind="own")      # the field still has its cron expression
    assert config.read_text() == before.replace('"0 5 * * *"', "0 5 * * *")
    assert scheduler.get_scheduler().get_job("backup_task_docs")


def test_a_refused_save_still_leads_back(client, config):
    before = config.read_text()
    response = _save(client, "docs", schedule_kind="own", cron="0 25 * * *")
    assert response.status_code == 422 and config.read_text() == before
    assert 'action="/tasks/save?next=schedule.index"' in response.get_data(as_text=True)


@pytest.mark.parametrize("address", ["/schedule/save", "/schedule/remove"])
def test_an_old_form_of_a_task_does_not_change_the_global_schedule(client, config, address):
    before = config.read_text()
    response = client.post(address, data={"cron": "0 3 * * *", "task_name": "docs"})
    assert response.status_code == 400 and config.read_text() == before


# --- the schedule step of the setup wizard ------------------------------------------


def _status_card(client) -> str:
    page = _page(client, "/setup/schedule")
    return _words(page[page.index("Status\n"):page.index("Finish setup\n")])


def test_the_wizard_shows_the_schedule_that_was_saved(client, config):
    """It said that there was none (#311)."""
    client.post("/schedule/save", data={"cron": "0 2 * * *", "enabled": "on"})
    card = _status_card(client)
    assert re.search(r"Active 0 2 \* \* \* Next run: [\d-]{10} 02:00", card)
    assert "No schedule set yet" not in card


def test_the_wizard_shows_a_schedule_that_is_off_and_none(client, config):
    client.post("/schedule/save", data={"cron": "0 2 * * *"})
    card = _status_card(client)
    assert "Disabled 0 2 * * * Schedule saved but not active." in card and "Next run" not in card
    client.post("/schedule/remove")
    assert "No schedule set yet." in _status_card(client)


def test_the_wizard_names_no_next_run_without_a_task_that_follows_it(app, client, config):
    """A task with a schedule of its own runs at another time."""
    raw = yaml.safe_load(config.read_text())
    config.write_text(yaml.dump({**raw, "tasks": raw["tasks"][1:]}))
    scheduler.refresh_jobs(app)
    card = _status_card(client)
    assert "Active 0 4 * * *" in card and "Next run" not in card
