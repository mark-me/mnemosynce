"""Counting the runs in the history from a moment you choose (#307)."""

import html
import re
import time
from datetime import datetime

import pytest

from backup_server.database import LogDB
from tests.test_dashboard_now import _run, _words
from web import stale
from web.clock import server_zone
from web.dashboard_data import (
    get_last_results,
    get_summary,
    get_task_durations,
    get_task_history,
)

ADDRESS = "/activity/count"


@pytest.fixture
def db(app):
    """Two tasks: t0 failed twice and succeeded once since, t1 succeeded once."""
    with LogDB(str(app.config["DB_PATH"])) as db:
        _run(db, "t0", 50, success=False)
        _run(db, "t0", 40, success=False)
        _run(db, "t0", 1)
        _run(db, "t1", 30)
        yield db


def _numbers(app, task: str | None = None) -> tuple:
    summary = get_summary(app.config["DB_PATH"], task)
    return summary["total_runs"], summary["failed_runs"], summary["success_rate"]


def _ago(hours: float) -> float:
    return time.time() - hours * 3600


def _page(client, task: str = "") -> str:
    response = client.get("/activity/", query_string={"task": task})
    return html.unescape(response.get_data(as_text=True))


def _since(page: str) -> str:
    return _words(page.split('id="count-from"')[1].split("</span>")[0].split(">", 1)[1])


# --- what counts --------------------------------------------------------------------


def test_every_run_counts_until_someone_chooses(app, db):
    assert _numbers(app) == (4, 2, 50) and _numbers(app, "t0") == (3, 2, 33)
    assert get_summary(app.config["DB_PATH"])["since"] is None


def test_a_run_counts_when_it_started_after_the_moment(app, db):
    db.count_runs_from(_ago(35))
    assert _numbers(app) == (2, 0, 100)
    assert _numbers(app, "t0") == (1, 0, 100) and _numbers(app, "t1") == (1, 0, 100)
    # It was going at that moment: its start is what tells
    _run(db, "t1", 36, success=False)
    assert _numbers(app, "t1") == (1, 0, 100)


def test_one_task_on_its_own(app, db):
    db.count_runs_from(_ago(35), "t0")
    assert _numbers(app, "t0") == (1, 0, 100) and _numbers(app, "t1") == (1, 0, 100)
    summary = get_summary(app.config["DB_PATH"])
    assert _numbers(app) == (2, 0, 100) and summary["since"] is None
    assert [other["task"] for other in summary["apart"]] == ["t0"]


def test_all_tasks_take_the_place_of_one(app, db):
    db.count_runs_from(_ago(0.5), "t0")
    db.count_runs_from(_ago(45))
    assert _numbers(app, "t0") == (2, 1, 50)
    assert get_summary(app.config["DB_PATH"])["apart"] == []
    db.count_runs_from(_ago(0.5), "t0")
    db.count_runs_from(None)
    assert _numbers(app) == (4, 2, 50)


def test_one_task_counts_every_run_while_the_others_do_not(app, db):
    db.count_runs_from(_ago(35))
    db.count_runs_from(None, "t0")
    assert _numbers(app, "t0") == (3, 2, 33) and _numbers(app, "t1") == (1, 0, 100)
    assert get_summary(app.config["DB_PATH"])["apart"] == [{"task": "t0", "since": None}]


def test_a_database_from_before_this_counts_every_run(app, db):
    db.db.execute("DROP TABLE count_from")
    assert _numbers(app) == (4, 2, 50)


# --- the buttons --------------------------------------------------------------------


def test_the_button_above_the_history_of_a_task(app, client, db):
    page = _page(client, "t0")
    assert _since(page) == "Every backup counts."
    assert "Count the backups of t0 from now? No backup is deleted" in page
    assert "Count every backup" not in page
    response = client.post(ADDRESS, data={"task": "t0"})
    assert response.location == "/activity/?task=t0#history"
    assert _numbers(app, "t0") == (0, 0, None) and _numbers(app, "t1") == (1, 0, 100)
    page = _page(client, "t0")
    today = datetime.now(server_zone()).strftime("%Y-%m-%d")
    assert _since(page).startswith(f"Counted since {today}")
    assert "0 backups 0 successful 0 failed" in _words(page)
    assert re.search(r"t0 since \S+ \S+ \S+\.", _since(_page(client)))
    assert client.post(ADDRESS, data={"task": "t0", "again": "1"}).location == \
        "/activity/?task=t0#history"
    assert _numbers(app, "t0") == (3, 2, 33) and _since(_page(client, "t0")) == \
        "Every backup counts."


def test_the_button_above_the_whole_history(app, client, db):
    assert "Count the backups of all tasks from now?" in _page(client)
    assert client.post(ADDRESS).location == "/activity/#history"
    assert _numbers(app) == (0, 0, None)
    client.post(ADDRESS, data={"task": "t1", "again": "1"})
    assert "t1 from the start." in _since(_page(client))
    client.post(ADDRESS, data={"again": "1"})
    assert _numbers(app) == (4, 2, 50) and _since(_page(client)) == "Every backup counts."


def test_a_task_nobody_knows_changes_nothing(app, client, db):
    assert client.post(ADDRESS, data={"task": "//evil"}).location == "/activity/#history"
    assert _numbers(app) == (4, 2, 50)


def test_it_needs_a_login(app, client, db):
    app.config["APP_ENV"] = "production"
    answer = app.test_client().post(ADDRESS)
    assert answer.status_code == 302 and "/login" in answer.location
    assert _numbers(app) == (4, 2, 50)


# --- nothing else changes -----------------------------------------------------------


def test_no_run_is_gone_and_nothing_else_looks_at_the_moment(app, client, db):
    path = app.config["DB_PATH"]

    def everything():
        now = 2_000_000_000.0
        return {
            "history": get_task_history(path), "last": get_last_results(path),
            "durations": get_task_durations(path), "success": db.last_success_ends(),
            "tasks": db.get_tasks_last_success(), "late": stale.late_tasks(app, now),
            "first": db.first_run_starts(), "summary": db.runs_between(0, now),
            "dashboard": re.sub(r'(csrf\S*|value)="[^"]*"|"now": [\d.]+', "",
                                client.get("/dashboard/").get_data(as_text=True)),
        }
    before = everything()
    db.count_runs_from(time.time())
    db.count_runs_from(time.time(), "t0")
    assert everything() == before
    assert len(re.findall('class="accordion-item"', _page(client))) == 4
