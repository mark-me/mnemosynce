"""The trial of a restore in the web UI: the button, the run after the monthly check, the history,
the dashboard, the page of a trial, and what is told of one that failed (#443)."""

import re
import shutil
import sqlite3

import pytest
import yaml

import backup_server.main as engine
from backup_server import trial_report
from backup_server.database import LogDB
from backup_server.settings_copy import Kept
from backup_server.trial_log import INTERRUPTED_TRIAL
from backup_server.weekly_summary import send_summary, summarise
from tests.test_snapshot_check import (  # noqa: F401 - the fixtures of a store with a snapshot
    OLD_TIME,
    SNAP,
    _wait_for_the_run,
    _write,
    store,
    web,
)
from web import monthly_check, runs, trials
from web.dashboard_data import get_task_history
from web.run_state import state

pytestmark = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")

GOOD = {"success": True, "completed": True, "stopped": False, "nothing": False, "faults": 0,
        "message": f"3 files came back from snapshot {SNAP}, all the same as here",
        "paths": ["b.txt", "a.txt"], "differences": [], "databases": []}
WRONG = {**GOOD, "success": False, "faults": 2,
         "message": f"Tried 2 files of snapshot {SNAP}: 1 difference: 1 different; "
                    "1 database: 1 damaged",
         "differences": [{"path": "b.txt", "kind": "different"}],
         "databases": [{"path": "notes.db", "state": "damaged",
                        "message": "notes.db is damaged: x. The task makes this copy: look at the "
                                   "database of the app itself."},
                       {"path": "music.db", "state": "sound",
                        "message": "music.db opens and is sound: 3 tables, 1.2 MB"}]}
NOT_DONE = {**GOOD, "success": False, "completed": False, "paths": ["a.txt"],
            "message": "ssh: connect to host nas port 22: No route to host"}


@pytest.fixture
def told(monkeypatch) -> list:
    """What is told at once: the email and the notification."""
    found = []

    def tell(app, config, what, compose, notice):
        found.append((compose("me@x", ["you@x"]), notice()))
        return True

    monkeypatch.setattr(trials, "tell", tell)
    return found


def _log(app) -> LogDB:
    return LogDB(str(app.config["DB_PATH"]))


def _stored(app, status: dict, task: str = "docs", start: float = OLD_TIME, **more) -> int:
    with _log(app) as db:
        found = db.trials.start(task, start, **more)
        db.trials.end(found, {**status, "dt_end": start + 65})
    return found


def _page(client, url: str) -> str:
    answer = client.get(url)
    assert answer.status_code == 200
    return answer.get_data(as_text=True)


def _keep_settings(monkeypatch) -> None:
    """There is a copy of the settings; it is not on this remote store."""
    monkeypatch.setattr(trials.settings_copy, "load",
                        lambda data: Kept(key=None, server="attic", number="1", made=OLD_TIME))


# --- the log -------------------------------------------------------------------------------


def test_a_trial_comes_back_from_the_history_as_it_ended(app):
    found = _stored(app, WRONG, monthly=True)
    with _log(app) as db:
        trial = db.trials.get(found)
        assert db.trials.get(found + 1) is None
    assert {name: trial[name] for name in WRONG} == WRONG
    assert (trial["task"], trial["monthly"], trial["interrupted"]) == ("docs", True, False)
    assert (trial["dt_start"], trial["dt_end"]) == (OLD_TIME, OLD_TIME + 65)


def test_the_last_trial_is_one_that_ended_and_nobody_stopped(app):
    _stored(app, GOOD)
    wrong = _stored(app, WRONG, start=OLD_TIME + 100)
    _stored(app, {**NOT_DONE, "stopped": True}, start=OLD_TIME + 200)
    settings = _stored(app, GOOD, task="")
    with _log(app) as db:
        db.trials.start("docs", OLD_TIME + 300)
        latest = db.trials.latest()
        assert db.trials.close_open() == 1 and db.trials.close_open() == 0
        assert latest == db.trials.latest()
    assert {name: trial["id"] for name, trial in latest.items()} == {"docs": wrong, "": settings}


def test_each_trial_is_in_one_report(app):
    first, second = _stored(app, GOOD), _stored(app, WRONG, start=OLD_TIME + 100)
    with _log(app) as db:
        db.trials.start("docs", OLD_TIME + 200)     # still going
        assert [t["id"] for t in db.trials.unreported()] == [first, second]
        db.trials.mark_reported([first])
        assert [t["id"] for t in db.trials.unreported()] == [second]
        summary = summarise(db, ["docs"], OLD_TIME + 50, OLD_TIME + 500)
        assert [line["ok"] for line in summary["trials"]] == [False]
        config = {"email_sender": "me@x", "email_report": "you@x"}
        assert send_summary(db, config, lambda *_: None, OLD_TIME + 50, OLD_TIME + 500)
        assert db.trials.unreported() == []


def test_a_history_of_before_the_trials_has_none(app):
    with _log(app):
        pass
    with sqlite3.connect(app.config["DB_PATH"]) as conn:
        conn.execute("DROP TABLE trial_run")
    assert get_task_history(app.config["DB_PATH"]) == []


# --- the button ----------------------------------------------------------------------------


def test_the_button_tries_a_restore(app, client, web):  # noqa: F811
    html = _page(client, "/snapshots/docs/")
    form = html.split('id="try-restore"')[1].split("</form>")[0]
    assert "Try a restore now" in form and "disabled" not in form and "csrf_token" in form
    answer = client.post("/trials/task/docs")
    assert answer.status_code == 302 and answer.location.endswith("/activity/")
    _wait_for_the_run()
    assert (state.snapshot()["kind"], state.snapshot()["success"]) == ("trial", True)
    assert state.snapshot()["task_name"] == "Trial of a restore of docs"
    (run,) = get_task_history(app.config["DB_PATH"])
    assert (run["kind"], run["task"], run["success"], run["monthly"]) \
        == ("trial", "docs", True, False)
    page = _page(client, f"/trials/{run['steps'][0]['id']}")
    assert f"3 files came back from snapshot {SNAP}, all the same as here" in page
    for name in ("letter.txt", "photos/a.jpg", "photos/b.jpg"):
        assert name in page
    assert f'href="/trials/{run["steps"][0]["id"]}"' in _page(client, "/activity/")


def test_the_button_works_with_the_monthly_check_off(app, client, web):  # noqa: F811
    config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    app.config["CONFIG_PATH"].write_text(yaml.dump({**config, "monthly_check": False}))
    client.post("/trials/task/docs")
    _wait_for_the_run()
    assert len(get_task_history(app.config["DB_PATH"])) == 1


def test_the_button_tries_the_copy_of_the_settings_too(app, client, web, monkeypatch, told):  # noqa: F811,E501
    _keep_settings(monkeypatch)
    monkeypatch.setattr(trials.SettingsTrial, "run", lambda self: {
        **NOT_DONE, "faults": 1, "monthly": False, "dt_start": OLD_TIME, "dt_end": OLD_TIME})
    client.post("/trials/task/docs")
    _wait_for_the_run()
    history = get_task_history(app.config["DB_PATH"])
    assert {run["task"]: run["success"] for run in history} \
        == {"docs": True, "The copy of the settings": False}
    assert [run["task"] for run in get_task_history(app.config["DB_PATH"], "docs")] == ["docs"]
    ((_, note),) = told
    assert "The copy of the settings" in note.title


def test_a_fault_is_found_and_told(app, client, web, told):  # noqa: F811
    _, remote, _ = web
    _write(remote / "docs" / SNAP / "photos" / "a.jpg", "z" * 1000)
    client.post("/trials/task/docs")
    _wait_for_the_run()
    assert state.snapshot()["success"] is False
    ((message, note),) = told
    assert message["Subject"] == note.title == "Trial of a restore failed: docs"
    assert note.event == "trial"
    page = _page(client, "/dashboard/")
    assert "The last trial of a restore did not go well:" in page and 'id="trial-ok"' not in page


@pytest.mark.parametrize("task, status", [("nothing-like-it", 404), ("docs", 302)])
def test_a_task_to_try_must_be_there_and_have_a_snapshot(app, client, web, monkeypatch, task,  # noqa: F811,E501
                                                         status):
    _keep_settings(monkeypatch)     # which is not tried by itself
    shutil.rmtree(web[0] / SNAP)
    answer = client.post(f"/trials/task/{task}")
    assert answer.status_code == status
    if status == 302:
        assert answer.location.endswith("/snapshots/docs/")
        assert "There is no snapshot of this task to try yet." \
            in _page(client, answer.location)
    assert get_task_history(app.config["DB_PATH"]) == [] and not runs.is_run_active()


# --- each month ----------------------------------------------------------------------------


@pytest.fixture
def order(monkeypatch) -> list:
    """What the monthly run did, with stand-ins for the runs."""
    done = []
    monkeypatch.setattr(runs, "run_checks", lambda app, jobs, **_: done.append("check") or True)
    monkeypatch.setattr(runs, "run_trials", lambda app, jobs, **_: done.extend(
        ("trial", job.task, job.monthly) for job in jobs))
    return done


def test_each_month_a_restore_is_tried_after_the_check(app, web, monkeypatch, order):  # noqa: F811
    _keep_settings(monkeypatch)
    monthly_check.run_monthly_check(app)
    assert order == ["check", ("trial", "docs", True), ("trial", "", True)]


def test_after_a_restart_only_what_did_not_begin_yet(app, web, order):  # noqa: F811
    monthly_check.run_monthly_check(app, check=False)
    assert order == [("trial", "docs", True)]


def test_who_stops_the_check_gets_no_trial(app, web, order, monkeypatch):  # noqa: F811
    monkeypatch.setattr(runs, "run_checks", lambda app, jobs, **_: order.append("check"))
    monthly_check.run_monthly_check(app)
    assert order == ["check"]


def test_one_setting_switches_off_both(app, web, order):  # noqa: F811
    config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    app.config["CONFIG_PATH"].write_text(yaml.dump({**config, "monthly_check": False}))
    monthly_check.run_monthly_check(app)
    assert order == []


# --- what is shown -------------------------------------------------------------------------


def test_the_page_of_a_trial_names_what_was_wrong_first(app, client, web):  # noqa: F811
    page = _page(client, f"/trials/{_stored(app, WRONG, monthly=True)}")
    files = re.findall(r'badge text-bg-(\w+) me-1">([^<]+)</span><span[^>]*>([^<]+)<', page)
    assert files == [("danger", "Different", "b.txt"), ("success", "The same as here", "a.txt")]
    databases = page.split('id="databases"')[1].split("</ul>")[0]
    assert "notes.db" in databases and "Damaged" in databases
    assert "music.db" in databases and "Opens and is sound" in databases
    assert "Faults found" in page and "by the monthly trial" in page


@pytest.mark.parametrize("status, badge", [
    (GOOD, "OK"),
    (NOT_DONE, "Not completed"),
    ({**NOT_DONE, "stopped": True, "message": "The trial was stopped."}, "Stopped"),
    ({**GOOD, "nothing": True, "paths": [], "message":
        "There is no copy of the settings on the remote store yet, so there is nothing to try."},
     "Nothing to try"),
])
def test_the_page_says_how_a_trial_ended(app, client, web, status, badge):  # noqa: F811
    page = _page(client, f"/trials/{_stored(app, status, task='')}")
    summary = page.split('id="trial-summary"')[1].split("</p>")[0]
    assert f">{badge}</span>" in summary
    # What was not compared is not called the same
    assert ("The same as here" in page) is (badge == "OK")
    assert ">The copy of the settings</span>" in page


def test_a_trial_that_is_going_or_was_interrupted(app, client, web):  # noqa: F811
    with _log(app) as db:
        found = db.trials.start("docs", OLD_TIME)
    assert ">Running</span>" in _page(client, f"/trials/{found}")
    runs.close_open_jobs(app)
    page = _page(client, f"/trials/{found}")
    assert ">Interrupted</span>" in page and INTERRUPTED_TRIAL in page


def test_a_trial_that_is_not_there(client, web):  # noqa: F811
    assert client.get("/trials/7").status_code == 404


def test_the_dashboard_says_when_a_restore_worked(app, client, web):  # noqa: F811
    assert 'id="trial-' not in _page(client, "/dashboard/")
    _stored(app, WRONG)
    _stored(app, WRONG, task="gone")    # not in the configuration any more
    _stored(app, GOOD, start=OLD_TIME + 100)
    page = _page(client, "/dashboard/")
    assert "A restore was last tried on" in page and 'id="trial-failed"' not in page


def test_the_dashboard_names_each_trial_that_failed(app, client, web):  # noqa: F811
    _stored(app, GOOD)
    found = _stored(app, NOT_DONE, task="")
    alert = _page(client, "/dashboard/").split('id="trial-failed"')[1].split("</ul>")[0]
    assert "The copy of the settings: ssh: connect" in alert and f'href="/trials/{found}"' in alert
    assert "docs" not in alert


def test_nothing_to_try_says_nothing_on_the_dashboard(app, client, web):  # noqa: F811
    _stored(app, {**GOOD, "nothing": True}, task="")
    assert 'id="trial-' not in _page(client, "/dashboard/")


def test_all_of_it_in_dutch(app, client, web):  # noqa: F811
    client.environ_base["HTTP_ACCEPT_LANGUAGE"] = "nl"
    found = _stored(app, WRONG)
    page = _page(client, f"/trials/{found}")
    assert "Proef met terugzetten" in page and "Anders" in page
    assert "De laatste proef met terugzetten ging niet goed:" in _page(client, "/dashboard/")
    assert "Nu terugzetten proberen" in _page(client, "/snapshots/docs/")


# --- what is told --------------------------------------------------------------------------


@pytest.mark.parametrize("status, monthly, urgent", [
    (GOOD, True, False),
    (WRONG, False, True),
    (NOT_DONE, False, False),   # by hand: the person sees it
    (NOT_DONE, True, True),
    ({**NOT_DONE, "stopped": True}, True, False),
    ({**GOOD, "nothing": True}, True, False),
])
def test_what_is_told_at_once(app, told, status, monthly, urgent):
    status = {**status, "task": "docs", "monthly": monthly, "dt_start": OLD_TIME}
    assert trials.tell_trials(app, [status]) is urgent
    assert len(told) == urgent


@pytest.mark.parametrize("statuses, subject", [
    ([WRONG], "Trial of a restore failed: docs"),
    ([NOT_DONE], "Trial of a restore could not be done: docs"),
    ([WRONG, WRONG, NOT_DONE], "2 trials of a restore failed"),
    ([NOT_DONE, NOT_DONE], "2 trials of a restore could not be done"),
])
def test_the_subject_says_what_went_wrong(statuses, subject):
    assert trial_report.subject([{"task": "docs", **one} for one in statuses]) == subject


def test_the_report_of_a_run_has_each_trial_once(app, tmp_path, monkeypatch):
    reported = []

    class Email:
        def __init__(self, **_):
            pass

        def send_mail(self, lst_task_status, trials=None, **_more):
            reported.append([trial["task"] for trial in trials])
            return len(reported) > 1    # the first one could not be sent

    monkeypatch.setattr(engine, "EmailReport", Email)
    monkeypatch.setattr(engine, "mail_server", lambda *a: type("S", (), {"send": None}))
    backup = {"email_sender": "a@x", "email_report": "r@x", "email_admin": "",
              "email_when": "every_run"}
    _stored(app, GOOD)
    with _log(app) as db:
        for _ in range(3):
            engine._report(backup, {}, db, [], None)
    assert reported == [["docs"], ["docs"], []]
