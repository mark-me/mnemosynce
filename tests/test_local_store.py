"""The local store on the dashboard: space, pace and the warning ahead (#58)."""

import email
import email.policy
import smtplib

import pytest
import yaml

from backup_server.config_file import store_warning_errors
from backup_server.database import LogDB
from backup_server.mail_server import MailServer
from web.store import _fill_per_day, check_store, local_store

DAY = 86400.0
NOW = 2_000_000_000.0
GB = 1_000_000_000
SIZE = 1000 * GB


def _config(app, **extra):
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "email_sender": "me@x", "email_report": "you@x", "email_admin": "admin@x",
        "tasks": [{"name": "photos", "dir_source": "/s"}, {"name": "docs", "dir_source": "/d"}],
        **extra,
    }))
    app.config.update(SMTP_HOST="mail.example.com", SMTP_PASSWORD="pw")


def _counts(app, frees: list[tuple[float, int]], used=None):
    """A count at each (days ago, free bytes), of the task photos."""
    with LogDB(str(app.config["DB_PATH"])) as db:
        with db.db:
            for days_ago, free in frees:
                db._insert_space("photos", {
                    "used": used if used is not None else 300 * GB,
                    "full_copies": 900 * GB, "store_size": SIZE, "store_free": free,
                    "dt_counted": NOW - days_ago * DAY, "snapshots": [],
                })


# --- the pace -----------------------------------------------------------------------


def test_the_pace_is_the_line_through_the_free_space():
    samples = [(NOW - d * DAY, SIZE, 500 * GB - (10 - d) * GB) for d in range(10, -1, -1)]
    assert _fill_per_day(samples) == pytest.approx(GB)


def test_retention_freeing_space_now_and_then_slows_the_pace():
    # 2 GB a day, and every fifth day retention frees 6 GB: about 0.8 GB a day
    free, samples = 500 * GB, []
    for d in range(20):
        free -= 2 * GB
        if d % 5 == 4:
            free += 6 * GB
        samples.append((NOW + d * DAY, SIZE, free))
    assert 0.5 * GB < _fill_per_day(samples) < 1.1 * GB


def test_less_than_two_days_of_counts_give_no_pace():
    assert _fill_per_day([(NOW, SIZE, 5 * GB)]) is None
    assert _fill_per_day([(NOW - DAY, SIZE, 6 * GB), (NOW, SIZE, 5 * GB)]) is None


# --- the local store ----------------------------------------------------------------


def test_no_store_before_the_first_count(app):
    _config(app)
    assert local_store(app, NOW) is None


def test_the_store_splits_backups_from_other_data(app):
    _config(app)
    _counts(app, [(1, 400 * GB)])
    store = local_store(app, NOW)
    assert (store["free"], store["backups"], store["other"]) == (400 * GB, 300 * GB, 300 * GB)
    assert store["pace"] is None and store["days_left"] is None and not store["warning"]
    assert (store["free_text"], store["size_text"]) == ("400 GB", "1.0 TB")


def test_a_task_no_longer_in_the_configuration_is_other_data(app):
    _config(app)
    _counts(app, [(1, 400 * GB)])
    app.config["CONFIG_PATH"].write_text(yaml.dump({"tasks": [{"name": "docs"}]}))
    assert local_store(app, NOW)["backups"] == 0


def test_the_store_is_full_in_so_many_days(app):
    _config(app)
    _counts(app, [(d, 40 * GB + d * GB) for d in range(10, -1, -1)])  # 1 GB a day, 40 GB free
    store = local_store(app, NOW)
    assert store["days_left"] == 40 and store["pace_text"] == "1.0 GB"
    assert store["warning"] is False


def test_the_store_warns_within_its_limit(app):
    _config(app)
    _counts(app, [(d, 10 * GB + d * GB) for d in range(10, -1, -1)])  # full in 10 days
    assert local_store(app, NOW)["warning"] is True
    _config(app, store_warning_days=7)
    assert local_store(app, NOW)["warning"] is False


def test_a_store_that_does_not_fill_up_does_not_warn(app):
    _config(app)
    _counts(app, [(d, 10 * GB - d * GB) for d in range(5, -1, -1)])  # freeing space
    store = local_store(app, NOW)
    assert store["pace"] < 0 and store["days_left"] is None and not store["warning"]


def test_counts_older_than_the_window_are_left_out(app):
    _config(app)
    _counts(app, [(60, 900 * GB), (40, 800 * GB), (1, 400 * GB)])
    assert local_store(app, NOW)["pace"] is None  # one count in the last 30 days


@pytest.mark.parametrize("value, errors", [(14, 0), (1, 0), (0, 1), (-3, 1), (2.5, 1),
                                           ("14", 1), (True, 1)])
def test_store_warning_days_is_checked(value, errors):
    assert len(store_warning_errors({"store_warning_days": value})) == errors


def test_the_config_editor_refuses_a_wrong_warning_limit(client):
    raw = yaml.dump({"dir_backup_local": "/l", "dir_backup_remote": "/r", "email_sender": "a@x",
                     "email_report": "a@x", "store_warning_days": 0,
                     "tasks": [{"name": "t", "dir_source": "/s"}]})
    resp = client.post("/config/", data={"raw_yaml": raw})
    assert resp.status_code == 422
    assert "store_warning_days must be a whole number" in resp.get_data(as_text=True)


# --- the email ----------------------------------------------------------------------


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(MailServer, "send", lambda self, sender, recipients, msg: sent.append(
        (recipients, email.message_from_string(msg, policy=email.policy.default))))
    return sent


def _filling(app, days_left=10, at=NOW):
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.db.execute("DELETE FROM space_count")
        db.db.commit()
    _counts(app, [(d - (at - NOW) / DAY, (days_left + d) * GB) for d in range(10, -1, -1)])


def test_an_email_goes_out_when_the_store_will_soon_be_full_and_repeats(app, mail):
    _config(app)
    _filling(app)
    assert check_store(app, NOW) is True
    recipients, message = mail[0]
    assert recipients == ["you@x", "admin@x"]
    assert message["Subject"] == "Local backup store almost full: full in about 10 days"
    text = message.get_body(("plain",)).get_content()
    assert "Fills up by about 1.0 GB a day" in text
    assert check_store(app, NOW + 3600) is False
    assert check_store(app, NOW + 2.9 * DAY) is False
    assert check_store(app, NOW + 3 * DAY) is True
    assert len(mail) == 2


def test_an_email_says_when_the_store_has_room_again(app, mail):
    _config(app)
    _filling(app)
    check_store(app, NOW)
    _config(app, store_warning_days=5)
    assert check_store(app, NOW + 3600) is True
    assert mail[-1][1]["Subject"] == "Local backup store has room again"
    assert check_store(app, NOW + 4 * DAY) is False
    assert len(mail) == 2


def test_no_email_while_the_store_has_room(app, mail):
    _config(app)
    _filling(app, days_left=100)
    assert check_store(app, NOW) is False
    assert mail == []


def test_an_email_that_failed_is_tried_at_the_next_check(app, monkeypatch):
    _config(app)
    _filling(app)

    def down(*args):
        raise smtplib.SMTPServerDisconnected("down")

    monkeypatch.setattr(MailServer, "send", down)
    assert check_store(app, NOW) is False
    sent = []
    monkeypatch.setattr(MailServer, "send", lambda *a: sent.append(a))
    assert check_store(app, NOW + 3600) is True
    assert len(sent) == 1


# --- the dashboard ------------------------------------------------------------------


def test_the_dashboard_shows_the_local_store(app, client, monkeypatch):
    _config(app)
    _counts(app, [(d, 40 * GB + d * GB) for d in range(10, -1, -1)])
    monkeypatch.setattr("web.store.time.time", lambda: NOW)
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'id="local-store"' in html
    assert "40 GB free" in html and "of 1.0 TB" in html
    assert "About 1.0 GB a day: full in about 40 days" in html
    assert 'id="local-store-warning"' not in html


def test_the_dashboard_warns_when_the_store_will_soon_be_full(app, client, monkeypatch):
    _config(app)
    _filling(app, days_left=9)
    monkeypatch.setattr("web.store.time.time", lambda: NOW)
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'id="local-store-warning"' in html
    assert "The local store is full in about 9 days" in html


def test_the_dashboard_without_a_count_has_no_store_card(client):
    assert 'id="local-store"' not in client.get("/dashboard/").get_data(as_text=True)


def test_a_store_moved_to_another_disk_starts_a_new_pace(app):
    _config(app)
    _counts(app, [(d, 10 * GB + d * GB) for d in range(10, 1, -1)])  # the old disk, filling up
    with LogDB(str(app.config["DB_PATH"])) as db:
        with db.db:
            db._insert_space("photos", {"used": 300 * GB, "full_copies": 900 * GB,
                                        "store_size": 4 * SIZE, "store_free": 3000 * GB,
                                        "dt_counted": NOW, "snapshots": []})
    store = local_store(app, NOW)
    assert store["size"] == 4 * SIZE and store["pace"] is None and not store["warning"]
