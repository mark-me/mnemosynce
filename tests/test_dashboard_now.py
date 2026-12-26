"""The dashboard says how things are now, and the history counts the runs (#278)."""

import html
import re
import time
from datetime import datetime, timedelta

import pytest
import yaml

from backup_server.database import LogDB
from tests.helpers import make_step, make_task_status
from web import scheduler
from web.clock import server_zone
from web.dashboard_data import get_last_results, get_summary
from web.dashboard_now import now_line

GOOD = {"counts": {"result": "succeeded"}}
FAILED = {"counts": {"result": "failed"}}
HOUR = 3600


# --- the line, for each rule of the design ------------------------------------------


def _line(results: dict, tasks=("photos", "docs"), warned=(), stores=(), planned=()):
    return now_line(list(tasks), results, set(warned), set(stores), list(planned))


@pytest.mark.parametrize("tasks, results, warned, stores, tone, text", [
    (("photos", "docs"), {"photos": GOOD, "docs": GOOD}, (), (),
     "good", "2 tasks have a good backup."),
    (("photos",), {"photos": GOOD}, (), (), "good", "1 task has a good backup."),
    (("photos", "docs"), {"photos": GOOD, "docs": FAILED}, (), (),
     "wrong", "1 task needs a look: docs."),
    (("photos", "docs"), {"photos": GOOD, "docs": {"counts": {"result": "interrupted"}}}, (), (),
     "wrong", "1 task needs a look: docs."),
    # A warning, also when the last run went well: late, a source without files, a missed run
    (("photos", "docs"), {"photos": GOOD, "docs": FAILED}, ("photos",), (),
     "wrong", "2 tasks need a look: photos, docs."),
    # A task that never ran, or was stopped each time, is no fault
    (("photos", "docs"), {"photos": GOOD}, (), (),
     "new", "1 task has a good backup. The first backup is still to come: docs."),
    (("photos", "docs"), {"photos": {"counts": None}}, (), (),
     "new", "The first backup is still to come: photos, docs."),
    # ... unless it is late
    (("photos",), {}, ("photos",), (), "wrong", "1 task needs a look: photos."),
    (("photos", "docs"), {"photos": FAILED}, (), (),
     "wrong", "1 task needs a look: photos. The first backup is still to come: docs."),
    (("photos",), {"photos": GOOD}, (), ("local",), "wrong", "The local store needs a look."),
    (("photos",), {"photos": GOOD}, (), ("remote",), "wrong", "The remote store needs a look."),
    (("photos",), {"photos": FAILED}, (), ("local", "remote"), "wrong",
     "1 task needs a look: photos. The local and the remote store need a look."),
    # A task that is not in the configuration any more says nothing about now
    (("photos",), {"photos": GOOD, "old": FAILED}, ("old",), (),
     "good", "1 task has a good backup."),
])
def test_what_the_line_says(app, tasks, results, warned, stores, tone, text):
    with app.test_request_context():
        line = _line(results, tasks, warned, stores)
    assert (line["tone"], line["text"]) == (tone, text)


def test_no_line_without_tasks(app):
    with app.test_request_context():
        assert _line({}, tasks=()) is None


def test_when_the_next_backup_is(app):
    now = datetime.now(server_zone())
    # Noon, as the days are told apart by their date
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    with app.test_request_context():
        def said(*planned):
            return _line({}, planned=planned)["next"]
        assert said() == "No backup is planned."
        assert re.fullmatch(r"Next: today at 12:00 \S+ \(docs\)\.", said((noon, "docs")))
        tomorrow, later = noon + timedelta(days=1), noon + timedelta(days=2)
        assert re.fullmatch(r"Next: tomorrow at 12:00 \S+ \(photos, music\)\.", said(
            (later, "docs"), (tomorrow, "photos"), (tomorrow, "music")))
        assert re.fullmatch(rf"Next: \w+ {later:%Y-%m-%d} 12:00 \S+ \(docs\)\.",
                            said((later, "docs")))


# --- the last result of each task ---------------------------------------------------


def _run(db, task: str, hours_ago: float, success: bool = True, interrupted: bool = False,
         **status) -> None:
    start = time.time() - hours_ago * HOUR
    steps = [{**make_step(step, success), "dt_start": start + n, "dt_end": start + n + 1}
             for n, step in enumerate(("backup", "retention", "sync"))]
    with db.db:
        db._insert_run({**make_task_status(task, success, steps), "dt_task_start": start,
                        "dt_task_end": start + 60, **status}, interrupted=interrupted)


@pytest.fixture
def db(app):
    with LogDB(str(app.config["DB_PATH"])) as db:
        yield db


def _results(app) -> dict:
    return {task: (r["last"]["result"], r["counts"] and r["counts"]["result"])
            for task, r in get_last_results(app.config["DB_PATH"]).items()}


def test_the_last_run_tells_and_one_that_was_stopped_does_not_count(app, db):
    _run(db, "good", 1)
    _run(db, "good", 5, success=False)
    _run(db, "bad", 5)
    _run(db, "bad", 1, success=False)
    _run(db, "stopped", 1, success=False, stopped=True)
    _run(db, "stopped", 5, success=False)
    _run(db, "never", 1, success=False, stopped=True)
    _run(db, "cut", 1, success=False, interrupted=True)
    assert _results(app) == {
        "good": ("succeeded", "succeeded"), "bad": ("failed", "failed"),
        "stopped": ("stopped", "failed"), "never": ("stopped", None),
        "cut": ("interrupted", "interrupted")}


def test_a_restore_is_no_backup(app, db):
    _run(db, "t0", 2)
    before = _results(app)
    db.start_restore("t0", time.time(), "2026-12-01", "a", "/x", "beside")
    assert _results(app) == before and get_summary(app.config["DB_PATH"])["total_runs"] == 1


def test_no_database_yet(tmp_path):
    assert get_last_results(tmp_path / "log.db") == {}
    assert get_summary(tmp_path / "log.db") == {
        "total_runs": 0, "successful_runs": 0, "failed_runs": 0, "stopped_runs": 0,
        "success_rate": None, "tasks": [], "has_runs": False, "since": None, "apart": []}


# --- the page -----------------------------------------------------------------------


@pytest.fixture
def three(app, monkeypatch):
    """Three tasks, of which none has a schedule."""
    path = app.config["CONFIG_PATH"]
    path.write_text(yaml.dump({
        "dir_backup_local": "/b", "dir_backup_remote": "/r",
        "tasks": [{"name": n, "dir_source": "/s"} for n in ("t0", "t1", "t2")]}))
    scheduler.refresh_jobs(app)
    return path


def _words(page: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", page)).split())


def _dashboard(client) -> str:
    return client.get("/dashboard/").get_data(as_text=True)


def _now(page: str) -> str:
    return _words(page.split('id="dashboard-now">')[1].split("</p>")[0])


def _row(page: str, task: str) -> str:
    return page.split(f'<tr data-task="{task}">')[1].split("</tr>")[0]


def test_the_dashboard_is_about_now(app, client, db, three):
    for hours in range(10, 20):
        _run(db, "t0", hours, success=False)
    for task in ("t0", "t1", "t2"):
        _run(db, task, 1)
    page = _dashboard(client)
    assert _now(page) == \
        "All is well: All 3 tasks have a good backup. No backup is planned."
    assert "Total runs" not in page and "Success rate" not in page
    assert "Succeeded" in _words(_row(page, "t0")) and "Failed" not in _words(_row(page, "t0"))


def test_the_dashboard_says_what_is_wrong_and_what_is_next(app, client, db, three):
    raw = yaml.safe_load(three.read_text())
    raw["schedule"] = {"cron": "0 3 * * *", "enabled": True}
    three.write_text(yaml.dump(raw))
    scheduler.refresh_jobs(app)
    _run(db, "t0", 1)
    _run(db, "t1", 1, success=False)
    page = _dashboard(client)
    assert re.match(r"Something is wrong: 1 task needs a look: t1\. The first backup is still to "
                    r"come: t2\. Next: (today|tomorrow) at 03:00 \S+ \(t0, t1, t2\)\.$", _now(page))
    assert "Not run yet" in _words(_row(page, "t2"))


def test_a_task_that_was_stopped_shows_the_run_before_it(client, db, three):
    _run(db, "t0", 5, success=False)
    _run(db, "t0", 1, success=False, stopped=True)
    page = _dashboard(client)
    assert re.search(r"Stopped \S+ \S+ \S+ Before it: Failed", _words(_row(page, "t0")))
    assert "1 task needs a look: t0." in _now(page)


def test_a_late_task_and_a_missed_run_need_a_look(app, client, db, three, monkeypatch):
    for task in ("t0", "t1", "t2"):
        _run(db, task, 1)
    monkeypatch.setattr("web.routes.dashboard.late_tasks",
                        lambda app: {"t0": {"days": 3, "limit": 2, "text": "No backup for 3 days"}})
    monkeypatch.setattr("web.routes.dashboard.missed_run_warnings", lambda db: [
        {"ids": [1], "when": "then", "reason": "why", "tasks": ["t2"]}])
    assert "2 tasks need a look: t0, t2." in _now(_dashboard(client))


def test_the_page_shows_when_the_next_backups_cannot_be_read(client, three, monkeypatch):
    def broken(app):
        raise RuntimeError("no scheduler")
    monkeypatch.setattr("web.routes.dashboard.get_job_status", broken)
    assert "The first backup is still to come: t0, t1, t2." in _now(_dashboard(client))


def test_a_task_that_is_not_in_the_configuration_any_more(client, db, three):
    for task in ("t0", "t1", "t2"):
        _run(db, task, 1)
    _run(db, "old", 100, success=False)
    page = _dashboard(client)
    assert "All 3 tasks have a good backup." in _now(page)
    row = _row(page, "old")
    assert "Not in the configuration any more" in row and "data-start-button" not in row
    assert "/dashboard/history/old" in row


def test_a_recent_run_that_went_well_takes_one_line(client, db, three):
    _run(db, "t0", 2)
    _run(db, "t1", 1, success=False)
    page = _dashboard(client).split("<!-- Recent runs -->")[1]
    failed, good = (part.split("list-group-item")[0] for part in page.split("data-run>")[1:])
    assert "Failed:" in failed and "Step pills" in failed and "sync" in _words(failed)
    assert "Succeeded:" in good and "Step pills" not in good


# --- the counts, in the history -----------------------------------------------------


def _counts(client, address: str) -> str:
    page = client.get(address).get_data(as_text=True)
    return _words(page.split('id="run-counts">')[1].split("</p>")[0])


def test_the_history_counts_all_runs_or_those_of_one_task(client, db, three):
    for hours in (1, 2, 3):
        _run(db, "t0", hours)
    _run(db, "t0", 4, success=False)
    _run(db, "t0", 5, success=False, stopped=True)
    _run(db, "t1", 1)
    assert _counts(client, "/dashboard/history") == \
        "6 backups 4 successful 1 failed 1 stopped Success rate: 80%"
    assert _counts(client, "/dashboard/history/t0") == \
        "5 backups 3 successful 1 failed 1 stopped Success rate: 75%"
    assert _counts(client, "/dashboard/history/t1") == \
        "1 backup 1 successful 0 failed Success rate: 100%"
    page = client.get("/dashboard/history/t1").get_data(as_text=True)
    assert 'href="/dashboard/history/t0"' in page        # the filter still has every task


def test_a_history_without_backups_has_no_counts(client, three):
    assert "run-counts" not in client.get("/dashboard/history").get_data(as_text=True)
