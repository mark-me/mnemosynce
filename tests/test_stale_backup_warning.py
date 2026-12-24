"""A warning when backups stopped (#56), and the last successful run (#118)."""

import email
import email.policy
import smtplib

import pytest
import yaml

from backup_server.config_file import stale_after_errors
from backup_server.database import LogDB
from backup_server.email_report import enrich_task_status
from backup_server.mail_server import MailServer
from tests.conftest import set_time_zone
from tests.helpers import make_step, make_task_status
from web.stale import check_stale, default_limit_days, late_tasks, limits

DAY = 86400.0
NOW = 2_000_000_000.0


def _run(db, name, end, backup=True, sync=True):
    steps = [make_step("backup", backup), make_step("retention", backup),
             make_step("sync", backup and sync)]
    status = make_task_status(name, success=backup and sync, steps=steps)
    status["dt_task_start"], status["dt_task_end"] = end - 600, end
    for step in steps:
        step["dt_start"], step["dt_end"] = end - 600, end - 300
    db.add_task_run(status)


# --- the last successful run (#118) -------------------------------------------------


def test_a_run_whose_sync_failed_is_not_the_last_success(db):
    _run(db, "t", 1000.0)
    _run(db, "t", 5000.0, sync=False)
    assert db.get_tasks_last_success() == {"t": 400.0}


def test_the_report_counts_days_from_the_last_whole_success(db):
    _run(db, "t", NOW - 3 * DAY)
    _run(db, "t", NOW - DAY, sync=False)
    status = make_task_status("t", success=False)
    status["dt_task_start"], status["dt_task_end"] = NOW - 10, NOW
    assert enrich_task_status([status], db)[0]["days_since_last_success"] == 3


# --- the limit ----------------------------------------------------------------------


@pytest.mark.parametrize("cron, days", [
    ("0 4 * * *", 2),      # daily
    ("0 * * * *", 2),      # hourly
    ("0 3 * * 0", 8),      # weekly
    ("0 4 * * 1-5", 4),    # weekdays: Friday to Monday is three days
    ("0 4 1 * *", 32),     # monthly
])
def test_the_default_limit_is_a_little_more_than_the_schedule(cron, days):
    assert default_limit_days(cron) == days


def test_a_day_of_25_hours_does_not_stretch_a_daily_limit(monkeypatch):
    set_time_zone(monkeypatch, "Europe/Amsterdam")
    default_limit_days.cache_clear()
    try:
        assert default_limit_days("30 2 * * *") == 2
    finally:
        default_limit_days.cache_clear()


def test_the_limit_comes_from_the_task_or_its_schedule():
    config = {
        "schedule": {"cron": "0 4 * * *", "enabled": False},
        "tasks": [
            {"name": "global"},
            {"name": "own", "schedule": {"cron": "0 3 * * 0", "enabled": True}},
            {"name": "set", "stale_after_days": 5},
            {"name": "set-and-weekly", "stale_after_days": 3,
             "schedule": {"cron": "0 3 * * 0"}},
        ],
    }
    # The global schedule is switched off, and still gives its limit
    assert limits(config) == {"global": 2, "own": 8, "set": 5, "set-and-weekly": 3}


def test_a_task_without_a_schedule_has_no_limit():
    assert limits({"tasks": [{"name": "by-hand"}]}) == {}


@pytest.mark.parametrize("value, errors", [(3, 0), (1, 0), (0, 1), (-2, 1), (1.5, 1),
                                           ("3", 1), (True, 1)])
def test_stale_after_days_is_checked(value, errors):
    assert len(stale_after_errors({"name": "t", "stale_after_days": value})) == errors


def test_the_config_editor_refuses_a_wrong_limit(app, client):
    raw = yaml.dump({"dir_backup_local": "/l", "dir_backup_remote": "/r", "email_sender": "a@x",
                     "email_report": "a@x",
                     "tasks": [{"name": "t", "dir_source": "/s", "stale_after_days": 0}]})
    resp = client.post("/config/", data={"raw_yaml": raw})
    assert resp.status_code == 422
    assert "stale_after_days must be a whole number" in resp.get_data(as_text=True)


# --- which tasks are late -----------------------------------------------------------


def _config(app, **task):
    config = {
        "email_sender": "me@x", "email_report": "you@x", "email_admin": "admin@x",
        "schedule": {"cron": "0 4 * * *", "enabled": True},
        "tasks": [{"name": "t0", **task}],
    }
    app.config["CONFIG_PATH"].write_text(yaml.dump(config))
    app.config.update(SMTP_HOST="mail.example.com", SMTP_PASSWORD="pw")


def _db(app):
    return LogDB(str(app.config["DB_PATH"]))


def test_a_task_within_its_limit_is_not_late(app):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 1.5 * DAY)
    assert late_tasks(app, NOW) == {}


def test_a_task_over_its_limit_is_late(app):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 3.2 * DAY)
    assert late_tasks(app, NOW) == {"t0": {"days": 3, "limit": 2, "text": "No backup for 3 days"}}


def test_a_failing_sync_makes_a_task_late_with_its_reason(app):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 4 * DAY)
        _run(db, "t0", NOW - 0.5 * DAY, sync=False)
    assert late_tasks(app, NOW)["t0"]["text"] == "No copy on the remote store for 4 days"


def test_a_task_that_never_succeeded_counts_from_its_first_run(app):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 5 * DAY, backup=False)
    assert late_tasks(app, NOW)["t0"]["text"] == "No backup for 5 days"


def test_a_task_that_never_ran_counts_from_when_it_is_watched(app, mail):
    _config(app)
    check_stale(app, NOW)
    assert late_tasks(app, NOW + DAY) == {}
    assert late_tasks(app, NOW + 2.5 * DAY)["t0"]["text"] == "No backup for 2 days"


# --- the email ----------------------------------------------------------------------


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(MailServer, "send", lambda self, sender, recipients, msg: sent.append(
        (recipients, email.message_from_string(msg, policy=email.policy.default))))
    return sent


def test_an_email_goes_out_when_a_task_goes_late_and_repeats_every_three_days(app, mail):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 3 * DAY)
    assert check_stale(app, NOW) is True
    recipients, message = mail[0]
    assert recipients == ["you@x", "admin@x"]
    assert message["Subject"] == "Backups stopped: t0 — no backup for 3 days"
    assert "the limit is 2 days" in message.get_body(("plain",)).get_content()

    assert check_stale(app, NOW + 3600) is False           # an hour later
    assert check_stale(app, NOW + 2.9 * DAY) is False      # not yet three days
    assert check_stale(app, NOW + 3 * DAY) is True         # again
    assert len(mail) == 2


def test_an_email_says_when_the_task_is_back(app, mail):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 3 * DAY)
    check_stale(app, NOW)
    with _db(app) as db:
        _run(db, "t0", NOW + 3600)
    assert check_stale(app, NOW + 7200) is True
    assert mail[-1][1]["Subject"] == "Backups back: t0"
    assert check_stale(app, NOW + 1.5 * DAY) is False      # back, and quiet
    assert len(mail) == 2


def test_the_warning_goes_out_without_any_run(app, mail):
    """A schedule switched off: no run, so no report, but the warning."""
    _config(app, schedule={"cron": "0 4 * * *", "enabled": False})
    check_stale(app, NOW)
    assert mail == []
    assert check_stale(app, NOW + 2.1 * DAY) is True
    assert mail[0][1]["Subject"] == "Backups stopped: t0 — no backup for 2 days"


def test_an_email_that_failed_is_tried_at_the_next_check(app, monkeypatch):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 3 * DAY)

    def down(*args):
        raise smtplib.SMTPServerDisconnected("down")

    monkeypatch.setattr(MailServer, "send", down)
    assert check_stale(app, NOW) is False
    sent = []
    monkeypatch.setattr(MailServer, "send", lambda *a: sent.append(a))
    assert check_stale(app, NOW + 3600) is True
    assert len(sent) == 1


def test_a_task_without_a_limit_is_never_emailed(app, mail):
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "email_sender": "me@x", "email_report": "you@x", "tasks": [{"name": "by-hand"}]}))
    app.config.update(SMTP_HOST="mail.example.com", SMTP_PASSWORD="pw")
    check_stale(app, NOW)
    assert check_stale(app, NOW + 30 * DAY) is False
    assert mail == []


# --- the dashboard ------------------------------------------------------------------


def test_the_dashboard_marks_a_late_task_and_counts_it(app, client, monkeypatch):
    _config(app)
    with _db(app) as db:
        _run(db, "t0", NOW - 3 * DAY)
    monkeypatch.setattr("web.stale.time.time", lambda: NOW)
    html = client.get("/dashboard/").get_data(as_text=True)
    assert "1 task without a successful backup for longer than its limit" in html
    assert 'title="The limit is 2 days">No backup for 3 days</button>' in html
