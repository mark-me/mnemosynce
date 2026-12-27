"""Push notifications, next to email or instead of it (#191)."""

import json
import logging
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

import backup_server.main as main_module
from backup_server.config_file import ConfigFile, email_address_errors
from backup_server.database import LOCAL, LogDB
from backup_server.mail_server import MailServer
from backup_server.notify import Notification, email_failed, find_notifier, notify
from backup_server.run_warning import failed_run
from tests.helpers import make_step, make_task_status
from web import store as store_module
from web import weekly_summary
from web.config_save import config_errors
from web.monthly_check import tell_checks
from web.stale import REPEAT_SECONDS, check_stale
from web.store import check_one

DAY = 86400.0
NOW = 2_000_000_000.0
NOTE = Notification("run_failed", "Backup failed: foto’s", ("foto’s: the sync step failed",))


class _Service(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.got.append((self.path, dict(self.headers), json.loads(body)))
        self.send_response(self.server.answer)
        if 300 <= self.server.answer < 400:
            self.send_header("Location", "/elsewhere")
        self.end_headers()

    def do_GET(self):
        self.server.got.append((self.path, "GET", None))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def service():
    """A server that takes notifications; ``got`` has what came in."""
    with ThreadingHTTPServer(("127.0.0.1", 0), _Service) as server:
        server.got, server.answer = [], 200
        server.url = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


@pytest.fixture
def hook(service):
    """The settings of a webhook on ``service``."""
    return {"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": f"{service.url}/hook"}


def _titles(service):
    return [body["title"] for _, _, body in service.got]


# --- each service -------------------------------------------------------------------


def test_ntfy(service):
    env = {"NOTIFY_SERVICE": "ntfy", "NOTIFY_URL": f"{service.url}/backups/",
           "NOTIFY_TOKEN": "tk_1", "WEB_URL": "https://backup.lan"}
    assert notify(env, NOTE)
    ((path, headers, body),) = service.got
    assert path == "/" and headers["Authorization"] == "Bearer tk_1"
    assert body == {"topic": "backups", "title": "Backup failed: foto’s",
                    "message": "foto’s: the sync step failed", "priority": 4,
                    "tags": ["warning"], "click": "https://backup.lan"}


def test_gotify(service):
    env = {"NOTIFY_SERVICE": "Gotify", "NOTIFY_URL": f"{service.url}/gotify/",
           "NOTIFY_TOKEN": "app", "WEB_URL": "http://backup.lan:5000"}
    assert notify(env, NOTE)
    ((path, headers, body),) = service.got
    assert path == "/gotify/message" and headers["X-Gotify-Key"] == "app"
    assert (body["title"], body["priority"]) == ("Backup failed: foto’s", 8)
    assert body["extras"]["client::notification"]["click"]["url"] == "http://backup.lan:5000"


def test_a_webhook(service, hook):
    assert notify(hook, NOTE)
    ((path, headers, body),) = service.got
    assert path == "/hook" and "Authorization" not in headers
    assert body == {"app": "mnemosynce", "event": "run_failed", "problem": True,
                    "title": "Backup failed: foto’s", "message": "foto’s: the sync step failed",
                    "url": ""}


def test_the_address_and_token_can_be_in_files(service, tmp_path):
    (tmp_path / "url").write_text(f"{service.url}/topic\n")
    (tmp_path / "token").write_text("tk_2\n")
    assert notify({"NOTIFY_SERVICE": "ntfy", "NOTIFY_URL_FILE": str(tmp_path / "url"),
                   "NOTIFY_TOKEN_FILE": str(tmp_path / "token")}, NOTE)
    ((_, headers, body),) = service.got
    assert (headers["Authorization"], body["topic"]) == ("Bearer tk_2", "topic")


def test_a_long_message_is_cut():
    note = Notification("run_failed", "t", tuple(f"task {n} " + "x" * 400 for n in range(30)))
    lines = note.message.splitlines()
    assert len(lines) == 11 and lines[-1] == "… and 20 more"
    assert len(note.message.encode()) < 4096


# --- the settings -------------------------------------------------------------------


def test_off_by_default():
    assert find_notifier({}) == (None, None)
    assert not notify({}, NOTE)


@pytest.mark.parametrize("env, message", [
    ({"NOTIFY_URL": "https://secret.lan/t"}, "NOTIFY_URL is set without NOTIFY_SERVICE"),
    ({"NOTIFY_SERVICE": "telegram"}, "must be 'ntfy', 'gotify' or 'webhook'"),
    ({"NOTIFY_SERVICE": "ntfy"}, "without NOTIFY_URL"),
    ({"NOTIFY_SERVICE": "ntfy", "NOTIFY_URL": "https://secret.lan"}, "needs the topic"),
    ({"NOTIFY_SERVICE": "ntfy", "NOTIFY_URL": "https://secret.lan/a/b"}, "needs the topic"),
    ({"NOTIFY_SERVICE": "ntfy", "NOTIFY_URL": "https://secret.lan/a?b=c"}, "without ? or #"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "secret.lan/t"}, "starts with http"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "file:///secret"}, "starts with http"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "http://secret:99999/"}, "not a valid address"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "http://[secret/"}, "not a valid address"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "http://a/sec ret"}, "holds a space"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "http://me:secret@a/"}, "must not hold a login"),
    ({"NOTIFY_SERVICE": "gotify", "NOTIFY_URL": "https://secret.lan"}, "Gotify needs the token"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "http://a/", "NOTIFY_TOKEN": "sec\nret"},
     "NOTIFY_TOKEN holds"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL_FILE": "/no/such/file"}, "there is no such file"),
    ({"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "http://a/", "WEB_URL": "backup.lan"},
     "WEB_URL must be an address"),
])
def test_wrong_settings_are_named_without_their_values(env, message):
    notifier, problem = find_notifier(env)
    assert notifier is None and message in problem
    assert "secret" not in problem and "sec" not in problem


def test_the_label_and_repr_hold_no_secrets():
    notifier, _ = find_notifier({"NOTIFY_SERVICE": "ntfy", "NOTIFY_TOKEN": "tk_secret",
                                 "NOTIFY_URL": "https://ntfy.lan:8443/secret-topic"})
    assert notifier.label == "ntfy (ntfy.lan:8443)"
    assert "secret" not in repr(notifier)


# --- when it fails ------------------------------------------------------------------


@pytest.mark.parametrize("answer, message", [
    (401, "check NOTIFY_TOKEN"), (403, "check NOTIFY_TOKEN"), (404, "check NOTIFY_URL"),
    (500, "it answered 500"), (301, "sends on to another address"), (308, "another address"),
])
def test_an_answer_other_than_success(service, hook, answer, message, caplog):
    service.answer = answer
    with caplog.at_level(logging.INFO):
        assert not notify(hook, NOTE)
    assert message in caplog.text and "/hook" not in caplog.text
    # A redirect is not followed: that would deliver nothing and look like success
    assert len(service.got) == 1


def test_a_server_that_is_not_there(caplog):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
        assert not notify({"NOTIFY_SERVICE": "webhook",
                           "NOTIFY_URL": f"http://127.0.0.1:{port}/secret"}, NOTE)
    assert "refused the connection" in caplog.text and "secret" not in caplog.text


# --- a run --------------------------------------------------------------------------


def test_the_failed_step_is_named():
    statuses = [make_task_status("a", False, [make_step("backup", True), make_step("sync", False)]),
                make_task_status("b", False, []), make_task_status("c")]
    note = failed_run(statuses, [])
    assert note.title == "Backup failed: 2 tasks"
    assert note.lines == ("a: the sync step failed", "b: the backup failed")


def test_only_an_earlier_run_that_did_not_complete():
    notice = {"kind": "interrupted", "task": "a", "dt": NOW, "detail": "sync"}
    note = failed_run([make_task_status("b")], [notice])
    assert note.title == "Backup did not complete: a"
    assert "interrupted during the sync step" in note.message


@pytest.fixture
def mail(monkeypatch):
    """The emails that were sent; ``mail.down`` makes sending fail."""
    class Mail(list):
        down = False

    sent = Mail()

    def send(self, sender, recipients, message):
        if sent.down:
            raise OSError("mail server down")
        sent.append(message)

    monkeypatch.setattr(MailServer, "send", send)
    return sent


ADDRESSES = {"email_sender": "a@x", "email_report": "r@x"}


@pytest.fixture
def run(tmp_path, hook):
    """Report a run with the given outcome and return the notices left to tell."""
    def report(success, config, env=None, notice=False):
        with LogDB(str(tmp_path / "log.db")) as db:
            if notice:
                with db.db:
                    db.db.execute("INSERT INTO notice (kind, id_task, dt, detail) "
                                  "VALUES ('missed', 't', ?, 'down')", (NOW,))
            main_module._report(
                {"email_admin": "", **config},
                {"GMAIL_PASSWORD": "pw", **(hook if env is None else env)}, db,
                [make_task_status("t", success)], tmp_path / "run.json")
            return len(db.unreported_notices())
    return report


def test_a_failed_run_is_told_both_ways(run, service, mail):
    run(False, ADDRESSES)
    assert len(mail) == 1 and _titles(service) == ["Backup failed: t"]


def test_a_run_that_went_well_gives_no_notification(run, service, mail):
    run(True, ADDRESSES)
    assert len(mail) == 1 and service.got == []


def test_without_email(run, service, mail):
    run(True, {})
    assert service.got == []
    assert run(False, {}, notice=True) == 0
    ((_, _, body),) = service.got
    assert mail == [] and body["message"].startswith("t: the backup step failed\nt: The scheduled")


def test_an_email_that_could_not_be_sent(run, service, mail):
    mail.down = True
    run(True, ADDRESSES)
    assert run(False, ADDRESSES, notice=True) == 0
    fine, failed = (body for _, _, body in service.got)
    assert (fine["event"], fine["title"]) == ("email_failed", "Email not sent: back-up report")
    assert failed["title"] == "Backup failed: t"
    assert failed["message"].startswith("The email about this could not be sent")


def test_notices_wait_until_someone_is_told(run, service, mail):
    service.answer = 500
    assert run(True, {}, notice=True) == 1
    service.answer, mail.down = 200, True
    assert run(True, ADDRESSES, env={}) == 1   # as before: email only, and it is down
    assert run(True, {}) == 0


def test_notices_are_not_kept_when_nobody_is_told(run):
    assert run(True, {}, env={}, notice=True) == 0


def test_a_notification_that_fails_does_not_stop_the_email(run, service, mail):
    service.answer = 500
    assert run(False, ADDRESSES, notice=True) == 0
    assert len(mail) == 1


# --- the warnings of the web app ----------------------------------------------------


@pytest.fixture
def told(app, hook):
    """The web app with a webhook and the given addresses."""
    app.config.update(hook)

    def write(**settings):
        config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
        for key in ("email_sender", "email_report", "email_admin"):
            config.pop(key, None)
        config["tasks"] = [{"name": "t", "dir_source": "/s", "stale_after_days": 2}]
        app.config["CONFIG_PATH"].write_text(yaml.dump({**config, **settings}))
        return app
    return write


def _late(app):
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_stale_state("t", NOW - 10 * DAY, None, None)


@pytest.mark.parametrize("addresses", [{}, ADDRESSES])
def test_late_backups_are_repeated_as_their_email_is(told, service, mail, addresses):
    app = told(**addresses)
    mail.down = True
    _late(app)
    assert check_stale(app, NOW)
    assert not check_stale(app, NOW + 3600)       # not every hour, also with the email down
    assert check_stale(app, NOW + REPEAT_SECONDS)
    assert len(service.got) == 2
    body = service.got[0][2]
    assert body["event"] == "backups_stopped" and "t: No backup for 10 days" in body["message"]
    assert ("could not be sent" in body["message"]) == bool(addresses)


def test_a_warning_nobody_got_is_tried_again(told, service):
    app = told()
    service.answer = 500
    _late(app)
    assert not check_stale(app, NOW)
    service.answer = 200
    assert check_stale(app, NOW + 3600)


def test_a_store_that_fills_up_and_has_room_again(told, service, monkeypatch):
    app = told()
    found = {"warning": True, "days_left": 5, "free": 5_000_000_000,
             "size": 1_000_000_000_000, "pace": 1e9}
    monkeypatch.setattr(store_module, "store", lambda *a, **k: found)
    assert check_one(app, LOCAL, NOW)
    found["warning"] = False
    assert check_one(app, LOCAL, NOW + DAY)
    full, room = (body for _, _, body in service.got)
    assert full["title"] == "Local backup store almost full: full in about 5 days"
    assert full["message"] == "5.0 GB free of 1.0 TB, and about 1.0 GB more a day."
    assert (room["title"], room["problem"]) == ("Local backup store has room again", False)


def test_a_check_with_a_fault(told, service):
    check = {"task": "t", "snapshot": "s", "against": "remote", "dt_start": NOW, "success": False,
             "faults": 2, "completed": True, "message": "2 differences"}
    assert tell_checks(told(), [check])
    ((_, _, body),) = service.got
    assert body["event"] == "check" and body["message"] == "t s: 2 differences"


def test_a_summary_that_cannot_be_sent_is_said_once(told, service, mail, monkeypatch):
    monkeypatch.setattr(weekly_summary, "_retry_after", 0.0)
    monkeypatch.setattr(weekly_summary, "_notified_moment", 0.0)
    app = told(**ADDRESSES, email_when="weekly")
    mail.down = True
    weekly_summary.check_summary(app, NOW)
    for hours in (0, 2, 4):
        assert not weekly_summary.check_summary(app, NOW + 7 * DAY + hours * 3600)
    assert _titles(service) == ["Email not sent: weekly summary"]
    assert email_failed("summary").event == "email_failed"


# --- email is optional --------------------------------------------------------------


@pytest.mark.parametrize("addresses, errors", [
    ({}, []),
    (ADDRESSES, []),
    ({"email_sender": "a@x"}, ["email_sender is set without email_report"]),
    ({"email_report": "a@x", "email_sender": ""}, ["email_report is set without email_sender"]),
])
def test_both_addresses_or_neither(addresses, errors, minimal_config):
    found = email_address_errors(addresses)
    assert len(found) == len(errors) and all(e in f for e, f in zip(errors, found, strict=True))
    config = yaml.safe_load(minimal_config.read_text())
    for key in ADDRESSES:
        del config[key]
    config.update(addresses)
    text = yaml.dump(config)
    assert [e for e in config_errors(text) if "email" in e] == found
    minimal_config.write_text(text)
    if len(addresses) == 1:
        with pytest.raises(KeyError, match="email_report"):
            ConfigFile(str(minimal_config)).read()
    else:
        # One that is there but empty was taken before, and still is
        assert ConfigFile(str(minimal_config)).read()["email_admin"] == ""


def test_the_dashboard_warns_when_nobody_is_told(told, client):
    app = told()
    assert b'id="nobody-told"' not in client.get("/dashboard/").data
    app.config["NOTIFY_URL"] = ""
    page = client.get("/dashboard/").data
    assert b"Notifications are not sent" in page and b"without NOTIFY_URL" in page
    app.config["NOTIFY_SERVICE"] = ""
    assert b"You will not hear when a backup fails" in client.get("/dashboard/").data
    told(**ADDRESSES)
    assert b'id="nobody-told"' not in client.get("/dashboard/").data


def test_the_pages_without_email(told, client, monkeypatch):
    from web.routes.schedule import _check_mail

    def switched_on():      # the General page shows its note "Email is off" by this switch
        page = client.get("/general/").data.decode()
        assert 'id="email-off" data-show-when="email="' in page
        return "checked" in re.search(r'<input[^>]*name="email"[^>]*>', page)[0]

    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    app = told()
    assert _check_mail(app) is None
    assert client.get("/schedule/").status_code == 200
    assert not switched_on()
    told(**ADDRESSES)
    assert switched_on()


# --- the test button ----------------------------------------------------------------


def test_the_test_button(told, client, service, monkeypatch):
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    app = told()
    page = client.get("/general/").data.decode()
    assert "webhook (127.0.0.1:" in page and "/hook" not in page
    answer = client.post("/connections/notification", json={}).get_json()
    assert answer["success"] and _titles(service) == ["Mnemosynce: test notification"]
    service.answer = 403
    answer = client.post("/connections/notification", json={}).get_json()
    assert not answer["success"] and "check NOTIFY_TOKEN" in answer["steps"][0]["detail"]
    app.config.update(NOTIFY_SERVICE="", NOTIFY_URL="")
    response = client.post("/connections/notification", json={})
    assert response.status_code == 400 and "Notifications are off" in response.get_json()["error"]
    assert b"Notifications are off" in client.get("/general/").data

