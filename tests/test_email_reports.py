"""Email through any mail server, when you want it (#55, #67, #114)."""

import email
import email.policy
import os
import smtplib
import time
from datetime import datetime

import pytest
import yaml

import backup_server.main as main_module
from backup_server.config_file import email_errors, summary_time
from backup_server.database import LogDB
from backup_server.mail_server import (
    MailServer,
    MailSettingsError,
    find_mail_server,
    mail_server,
)
from backup_server.weekly_summary import compose, subject, summarise
from tests.conftest import set_time_zone
from tests.helpers import make_step, make_task_status
from web import weekly_summary
from web.weekly_summary import check_summary, last_moment

# --- the mail server ------------------------------------------------------------


def test_without_smtp_host_it_is_gmail_as_before():
    server = mail_server({"GMAIL_PASSWORD": "app-pw"}, "me@gmail.com")
    assert (server.host, server.port, server.security) == ("smtp.gmail.com", 465, "ssl")
    assert (server.user, server.password) == ("me@gmail.com", "app-pw")


def test_the_gmail_password_can_come_from_a_file(tmp_path):
    secret = tmp_path / "pw"
    secret.write_text("from-file\n")
    server = mail_server({"GMAIL_PASSWORD_FILE": str(secret)}, "me@gmail.com")
    assert server.password == "from-file"


@pytest.mark.parametrize("env, port, security", [
    ({}, 587, "starttls"),
    ({"SMTP_SECURITY": "ssl"}, 465, "ssl"),
    ({"SMTP_SECURITY": "STARTTLS"}, 587, "starttls"),
    ({"SMTP_PORT": "465"}, 465, "ssl"),
    ({"SMTP_PORT": "2525"}, 2525, "starttls"),
    ({"SMTP_PORT": "2465", "SMTP_SECURITY": "ssl"}, 2465, "ssl"),
])
def test_port_and_security_follow_each_other(env, port, security):
    server = mail_server({"SMTP_HOST": "mail.example.com", "SMTP_PASSWORD": "pw", **env},
                         "me@example.com")
    assert (server.host, server.port, server.security) == ("mail.example.com", port, security)


def test_the_login_is_the_sender_unless_smtp_user_is_set(tmp_path):
    base = {"SMTP_HOST": "mail.example.com", "SMTP_PASSWORD": "pw"}
    assert mail_server(base, "me@example.com").user == "me@example.com"
    assert mail_server({**base, "SMTP_USER": "login"}, "me@example.com").user == "login"
    secret = tmp_path / "pw"
    secret.write_text("filed")
    server = mail_server({"SMTP_HOST": "h", "SMTP_PASSWORD_FILE": str(secret)}, "me@example.com")
    assert server.password == "filed"


@pytest.mark.parametrize("env, message", [
    ({}, "No mail server is set"),
    ({"SMTP_HOST": "h"}, "without SMTP_PASSWORD"),
    ({"SMTP_HOST": "h", "SMTP_PASSWORD": "pw", "SMTP_SECURITY": "tls"}, "SMTP_SECURITY must be"),
    ({"SMTP_HOST": "h", "SMTP_PASSWORD": "pw", "SMTP_PORT": "smtp"}, "SMTP_PORT must be"),
    ({"SMTP_HOST": "h", "SMTP_PASSWORD": "pw", "SMTP_PORT": "70000"}, "SMTP_PORT must be"),
    ({"SMTP_HOST": "h", "SMTP_PASSWORD_FILE": "/nonexistent/pw"}, "Cannot read SMTP_PASSWORD_FILE"),
])
def test_a_missing_or_wrong_setting_is_named(env, message):
    with pytest.raises(MailSettingsError, match=message):
        mail_server(env, "me@example.com")


def test_a_password_file_that_cannot_be_read_says_why(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    locked = tmp_path / "locked"
    locked.write_text("pw")
    locked.chmod(0)
    cases = {str(tmp_path / "gone"): "there is no such file", str(folder): "it is a folder"}
    if not os.access(locked, os.R_OK):  # as root every file can be read
        cases[str(locked)] = "Mnemosynce may not read it"
    for path, reason in cases.items():
        server, problem = find_mail_server({"GMAIL_PASSWORD_FILE": path}, "me@gmail.com")
        assert server is None
        assert problem == f"Cannot read GMAIL_PASSWORD_FILE ({path}): {reason}."


def test_finding_the_server_gives_the_problem_instead_of_raising():
    server, problem = find_mail_server({"SMTP_HOST": "h", "SMTP_PORT": "x"}, "me@example.com")
    assert (server, problem) == (None, "SMTP_PORT must be a port number, not 'x'.")
    server, problem = find_mail_server({"GMAIL_PASSWORD": "pw"}, "me@gmail.com")
    assert (server.host, problem) == ("smtp.gmail.com", None)


def test_the_password_is_not_in_the_repr():
    assert "secret" not in repr(MailServer("h", 587, "starttls", "u", "secret"))


class _FakeSMTP:
    """Records what a connection does, as smtplib.SMTP and SMTP_SSL would."""

    calls: list = []

    def __init__(self, host, port, **kwargs):
        self.calls.append(("open", type(self).__name__, host, port, "context" in kwargs))

    def starttls(self, context=None):
        self.calls.append(("starttls", context is not None))

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def sendmail(self, from_addr, to_addrs, msg):
        self.calls.append(("sendmail", from_addr, to_addrs))

    def close(self):
        self.calls.append(("close",))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class SMTP(_FakeSMTP):
    pass


class SMTP_SSL(_FakeSMTP):  # noqa: N801 - the name smtplib gives it
    pass


@pytest.fixture
def fake_smtp(monkeypatch):
    _FakeSMTP.calls = []
    monkeypatch.setattr("backup_server.mail_server.smtplib.SMTP", SMTP)
    monkeypatch.setattr("backup_server.mail_server.smtplib.SMTP_SSL", SMTP_SSL)
    return _FakeSMTP.calls


def test_ssl_connects_encrypted_from_the_start(fake_smtp):
    MailServer("h", 465, "ssl", "u", "pw").send("me@x", ["a@x", "b@x"], "message")
    assert fake_smtp == [("open", "SMTP_SSL", "h", 465, True), ("login", "u", "pw"),
                         ("sendmail", "me@x", ["a@x", "b@x"]), ("close",)]


def test_starttls_upgrades_the_connection_before_the_login(fake_smtp):
    MailServer("h", 587, "starttls", "u", "pw").send("me@x", ["a@x"], "message")
    assert fake_smtp == [("open", "SMTP", "h", 587, False), ("starttls", True),
                         ("login", "u", "pw"), ("sendmail", "me@x", ["a@x"]), ("close",)]


def test_a_server_without_starttls_is_closed_and_refused(fake_smtp, monkeypatch):
    def refuse(self, context=None):
        raise smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server.")

    monkeypatch.setattr(SMTP, "starttls", refuse)
    with pytest.raises(smtplib.SMTPNotSupportedError):
        MailServer("h", 587, "starttls", "u", "pw").send("me@x", ["a@x"], "message")
    assert ("close",) in fake_smtp
    assert not any(call[0] == "login" for call in fake_smtp)


# --- when a run is emailed --------------------------------------------------------


class _Task:
    """A BackupTask stand-in whose run succeeds or fails."""

    success = True

    def __init__(self, **kw):
        self._name = kw["task"]["name"]

    def start(self):
        return make_task_status(self._name, success=_Task.success)


def _engine(tmp_path, monkeypatch, sent, email_when=None, settings=None):
    config = {
        "dir_backup_local": str(tmp_path / "local"),
        "dir_backup_remote": "user@host:/remote",
        "email_sender": "me@example.com",
        "email_report": "report@example.com",
        "email_admin": "admin@example.com",
        "tasks": [{"name": "t0", "dir_source": str(tmp_path)}],
    }
    if email_when:
        config["email_when"] = email_when
    path = tmp_path / "config.yml"
    path.write_text(yaml.dump(config))
    monkeypatch.setattr(main_module, "BackupTask", _Task)
    monkeypatch.setattr(main_module, "get_config", lambda: type("C", (), {
        "DB_PATH": tmp_path / "log.db", "SSH_CONFIG_PATH": None})())
    monkeypatch.setattr(MailServer, "send",
                        lambda self, sender, recipients, msg: sent.append(recipients))
    monkeypatch.chdir(tmp_path)
    return lambda: main_module.main(file_config=str(path),
                                    mail_settings=settings or {"GMAIL_PASSWORD": "pw"})


@pytest.mark.parametrize("email_when, success, emailed", [
    (None, True, True),
    ("every_run", True, True),
    ("every_run", False, True),
    ("failures", True, False),
    ("failures", False, True),
    ("weekly", True, False),
    ("weekly", False, True),
])
def test_a_run_is_emailed_as_email_when_says(tmp_path, monkeypatch, email_when, success, emailed):
    sent = []
    _Task.success = success
    _engine(tmp_path, monkeypatch, sent, email_when)()
    assert bool(sent) is emailed


def test_a_failed_run_also_goes_to_the_admin(tmp_path, monkeypatch):
    sent = []
    _Task.success = False
    _engine(tmp_path, monkeypatch, sent, "failures")()
    assert sent == [["report@example.com", "admin@example.com"]]


def test_with_failures_an_earlier_missed_run_is_emailed(tmp_path, monkeypatch):
    sent = []
    _Task.success = True
    with LogDB(str(tmp_path / "log.db")) as db:
        db.add_missed_run("t0", time.time() - 3600, "down")
    _engine(tmp_path, monkeypatch, sent, "failures")()
    assert len(sent) == 1


def test_without_a_mail_server_the_backup_still_runs(tmp_path, monkeypatch):
    sent = []
    _Task.success = True
    _engine(tmp_path, monkeypatch, sent, settings={"SMTP_HOST": "h"})()
    assert sent == []
    assert "without SMTP_PASSWORD" in (tmp_path / "log.json").read_text()
    with LogDB(str(tmp_path / "log.db")) as db:
        assert db.runs_between(0, time.time() + 1)[0]["task"] == "t0"


# --- the configuration ------------------------------------------------------------


@pytest.mark.parametrize("config, errors", [
    ({}, 0),
    ({"email_when": "weekly", "email_summary_day": "Friday", "email_summary_time": "18:30"}, 0),
    ({"email_summary_time": 510}, 0),  # 8:30 unquoted: YAML reads 510
    ({"email_when": "daily"}, 1),
    ({"email_summary_day": "someday"}, 1),
    ({"email_summary_time": "25:00"}, 1),
    ({"email_summary_time": "8"}, 1),
    ({"email_summary_time": True}, 1),
])
def test_email_settings_are_checked(config, errors):
    assert len(email_errors(config)) == errors


def test_an_unquoted_time_reads_as_written():
    assert summary_time(yaml.safe_load("t: 8:30")["t"]) == (8, 30)
    assert summary_time(yaml.safe_load("t: '08:30'")["t"]) == (8, 30)


def test_the_config_editor_refuses_a_wrong_choice(app, client):
    raw = yaml.dump({"dir_backup_local": "/l", "dir_backup_remote": "/r", "email_sender": "a@x",
                     "email_report": "a@x", "email_when": "sometimes",
                     "tasks": [{"name": "t", "dir_source": "/s"}]})
    resp = client.post("/config/", data={"raw_yaml": raw})
    assert resp.status_code == 422
    assert "email_when must be one of" in resp.get_data(as_text=True)


# --- the schedule page --------------------------------------------------------------


def test_the_schedule_page_shows_the_choice(app, client):
    html = client.get("/schedule/").get_data(as_text=True)
    assert 'value="every_run" checked' in html
    assert 'value="08:00"' in html


def test_the_choice_is_saved_in_the_configuration(app, client):
    resp = client.post("/schedule/email", data={
        "email_when": "weekly", "email_summary_day": "friday", "email_summary_time": "18:30"})
    assert resp.status_code == 302
    saved = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    assert (saved["email_when"], saved["email_summary_day"], saved["email_summary_time"]) == \
        ("weekly", "friday", "18:30")
    assert len(saved["tasks"]) == 8
    html = client.get("/schedule/").get_data(as_text=True)
    assert 'value="weekly" checked' in html
    assert '<option value="friday" selected>' in html


def test_a_wrong_choice_is_not_saved(app, client):
    before = app.config["CONFIG_PATH"].read_text()
    client.post("/schedule/email", data={
        "email_when": "hourly", "email_summary_day": "monday", "email_summary_time": "08:00"})
    assert app.config["CONFIG_PATH"].read_text() == before


@pytest.mark.parametrize("email_when, checked", [("every_run", True), ("failures", False)])
def test_run_now_checks_the_mail_server_only_when_every_run_is_emailed(
    app, email_when, checked, monkeypatch
):
    from web.routes import schedule

    app.config["CONFIG_PATH"].write_text(yaml.dump({"email_when": email_when,
                                                    "email_sender": "me@x"}))
    logins = []
    monkeypatch.setattr(MailServer, "connect", lambda self, timeout: _Login(logins))
    assert schedule._check_mail(app) is None
    assert bool(logins) is checked


class _Login:
    def __init__(self, logins):
        self.logins = logins

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def login(self, user, password):
        self.logins.append(user)


# --- the test email ------------------------------------------------------------------


def _send_test(app, client, monkeypatch, **settings):
    app.config["CONFIG_PATH"].write_text(yaml.dump({"email_sender": "me@example.com"}))
    app.config.update(settings)
    sent = []

    class _Conn(_Login):
        def sendmail(self, sender, recipients, msg):
            sent.append((sender, recipients, msg))

    monkeypatch.setattr(MailServer, "connect", lambda self, timeout: _Conn([]))
    return client.post("/connections/email", json={"recipient": "to@example.com"}), sent


def test_the_test_email_goes_through_the_server_that_is_set(app, client, monkeypatch):
    resp, sent = _send_test(app, client, monkeypatch, SMTP_HOST="mail.example.com",
                            SMTP_PASSWORD="pw")
    result = resp.get_json()
    assert result["success"] is True
    assert result["steps"][0]["label"] == "Connect to mail.example.com:587 (STARTTLS)"
    assert sent[0][:2] == ("me@example.com", ["to@example.com"])
    assert "mail.example.com:587 (STARTTLS)" in sent[0][2]


def test_the_test_email_names_a_setting_that_is_missing(app, client, monkeypatch):
    resp, sent = _send_test(app, client, monkeypatch, SMTP_HOST="mail.example.com")
    assert resp.status_code == 400
    assert "without SMTP_PASSWORD" in resp.get_json()["error"]
    assert sent == []


def test_a_refused_login_says_what_to_check(app, client, monkeypatch):
    app.config["CONFIG_PATH"].write_text(yaml.dump({"email_sender": "me@example.com"}))
    app.config.update(SMTP_HOST="mail.example.com", SMTP_PASSWORD="wrong")

    class _Refuse(_Login):
        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(535, b"no")

    monkeypatch.setattr(MailServer, "connect", lambda self, timeout: _Refuse([]))
    steps = client.post("/connections/email", json={}).get_json()["steps"]
    assert steps[-1]["detail"] == "Authentication failed — check SMTP_USER and SMTP_PASSWORD."


_PAGES = ["/connections/", "/setup/connections"]


def _email_card(app, client, **settings):
    """The email test card of the Connections page and the wizard's step (#122)."""
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "email_sender": "me@example.com",
        "tasks": [{"name": "t", "dir_source": "me@host:/src"}],  # the wizard's step needs a host
    }))
    app.config.update(settings)
    cards = []
    for page in _PAGES:
        html = client.get(page).get_data(as_text=True)
        assert "Gmail SMTP" not in html
        start = html.index('<i class="bi bi-envelope" aria-hidden="true"></i>')
        cards.append(html[start:html.index("Run test", start)])
    return cards


def test_the_email_card_names_the_server_that_is_set(app, client):
    for card in _email_card(app, client, SMTP_HOST="mail.example.com", SMTP_SECURITY="ssl",
                            SMTP_PASSWORD="pw"):
        assert "Sends a test email through mail.example.com:465 (SSL)" in card


def test_the_email_card_names_gmail_without_smtp_host(app, client):
    for card in _email_card(app, client, SMTP_HOST="", GMAIL_PASSWORD="pw"):
        assert "Sends a test email through smtp.gmail.com:465 (SSL)" in card


def test_the_email_card_says_when_the_settings_are_not_complete(app, client):
    for card in _email_card(app, client, SMTP_HOST="mail.example.com", SMTP_PASSWORD=""):
        assert "Its settings are not complete yet" in " ".join(card.split())


# --- the weekly summary --------------------------------------------------------------


def _run(db, name, start, success=True, steps=None):
    status = make_task_status(name, success=success, steps=steps)
    status["dt_task_start"], status["dt_task_end"] = start, start + 60
    for step in status["steps"]:
        step["dt_start"] = start
    db.add_task_run(status)


def test_the_summary_counts_runs_per_task_and_lists_what_went_wrong(db):
    week = 1_000_000.0
    _run(db, "photos", week + 10)
    _run(db, "photos", week + 20)
    failed = [make_step("backup", True), make_step("retention", True),
              {**make_step("sync", False), "skip_reason": "Remote destination not reachable: x"}]
    _run(db, "photos", week + 30, success=False, steps=failed)
    _run(db, "photos", week - 10)  # the week before
    db.add_missed_run("docs", week + 40, "down")

    summary = summarise(db, ["photos", "docs", "music"], week, week + 100)

    assert [(t["name"], t["runs"], t["succeeded"], t["ok"]) for t in summary["tasks"]] == [
        ("photos", 3, 2, False), ("docs", 0, 0, False), ("music", 0, 0, False)]
    assert [(p["task"], p["text"]) for p in summary["problems"]] == [
        ("photos", "The sync step failed: Remote destination not reachable: x"),
        ("docs", "The scheduled run of " + summary["problems"][1]["when"]
         + " did not run: Mnemosynce was not running"),
    ]
    assert subject(summary) == "Weekly back-up summary · 2 problems"


def test_an_interrupted_run_is_listed_once(db):
    week = 1_000_000.0
    db.open_run({"name": "t0", "dt_task_start": week + 5, "steps": [],
                 "step": {"step": "sync", "dt_start": week + 6}})
    db.close_interrupted_runs(lambda lock: False)
    problems = summarise(db, ["t0"], week, week + 100)["problems"]
    assert [p["text"] for p in problems] == [
        "The run that started at " + problems[0]["when"] + " was interrupted during the sync step"]


def test_the_subject_says_when_all_went_well(db):
    _run(db, "t0", 1_000_010.0)
    assert subject(summarise(db, ["t0"], 1_000_000.0, 1_000_100.0)) == \
        "Weekly back-up summary · all 1 runs succeeded"
    assert subject(summarise(db, ["t0"], 2_000_000.0, 2_000_100.0)) == \
        "Weekly back-up summary · no runs"


def test_the_summary_email_escapes_html_but_not_text(db):
    _run(db, "<b>t0</b>", 1_000_010.0)
    message = compose(summarise(db, [], 1_000_000.0, 1_000_100.0), "me@x", "you@x")
    plain, html = (part.get_payload(decode=True).decode() for part in message.get_payload())
    assert "<b>t0</b>" in plain
    assert "&lt;b&gt;t0&lt;/b&gt;" in html and "<b>t0</b>" not in html
    assert message["To"] == "you@x"


# --- when the summary goes out -------------------------------------------------------


@pytest.mark.parametrize("now, moment", [
    ("2026-12-21 08:00", "2026-12-21 08:00"),  # Monday, at the moment
    ("2026-12-21 07:59", "2026-12-14 08:00"),  # Monday, a minute before
    ("2026-12-20 23:00", "2026-12-14 08:00"),  # Sunday
    ("2026-12-23 12:00", "2026-12-21 08:00"),  # Wednesday
])
def test_the_last_moment_is_the_last_one_that_passed(now, moment):
    at = last_moment("monday", 8, 0, datetime.fromisoformat(now))
    assert at == datetime.fromisoformat(moment)


def test_the_moment_keeps_its_wall_clock_time_across_summer_time(monkeypatch):
    set_time_zone(monkeypatch, "Europe/Amsterdam")
    from web.clock import server_zone

    # Summer time starts on Sunday 29 March 2026; the Monday after, 08:00 is CEST
    now = datetime(2026, 3, 30, 9, 0, tzinfo=server_zone())
    at = last_moment("sunday", 8, 0, now)
    assert (at.day, at.hour, at.utcoffset().total_seconds()) == (29, 8, 7200)


def _weekly(app, **extra):
    config = {"email_when": "weekly", "email_sender": "me@x", "email_report": "you@x",
              "tasks": [{"name": "t0"}], **extra}
    app.config["CONFIG_PATH"].write_text(yaml.dump(config))
    app.config.update(SMTP_HOST="mail.example.com", SMTP_PASSWORD="pw")


@pytest.fixture
def summaries(monkeypatch):
    sent = []
    monkeypatch.setattr(weekly_summary, "_retry_after", 0.0)
    monkeypatch.setattr(MailServer, "send",
                        lambda self, sender, recipients, msg: sent.append((recipients, msg)))
    return sent


def _at(text: str) -> float:
    return datetime.fromisoformat(text + "+00:00").timestamp()


def test_the_first_check_only_starts_counting(app, summaries):
    _weekly(app)
    assert check_summary(app, now=_at("2026-12-23 12:00")) is False
    assert summaries == []
    assert check_summary(app, now=_at("2026-12-28 07:55")) is False
    assert check_summary(app, now=_at("2026-12-28 08:05")) is True
    assert check_summary(app, now=_at("2026-12-28 08:10")) is False
    assert len(summaries) == 1
    assert summaries[0][0] == ["you@x"]


def test_a_summary_missed_while_down_goes_out_at_the_next_check(app, summaries):
    _weekly(app, email_summary_day="friday", email_summary_time="18:00")
    check_summary(app, now=_at("2026-12-14 12:00"))
    assert check_summary(app, now=_at("2026-12-18 17:55")) is False
    assert check_summary(app, now=_at("2026-12-20 09:00")) is True  # down from Friday to Sunday


def test_a_summary_covers_at_most_the_week_before_its_moment(app, summaries):
    _weekly(app)
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_last_summary(_at("2026-11-02 08:00"))
        _run(db, "t0", _at("2026-11-20 10:00"))  # more than a week before the moment
        _run(db, "t0", _at("2026-12-18 10:00"))
    assert check_summary(app, now=_at("2026-12-21 08:05")) is True
    message = email.message_from_string(summaries[0][1], policy=email.policy.default)
    assert message["Subject"] == "Weekly back-up summary · all 1 runs succeeded"


def test_without_weekly_no_summary_goes_out(app, summaries):
    _weekly(app, email_when="failures")
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_last_summary(_at("2026-12-01 08:00"))
    assert check_summary(app, now=_at("2026-12-21 08:05")) is False
    assert summaries == []


def test_a_summary_that_failed_is_tried_again_an_hour_later(app, monkeypatch):
    _weekly(app)
    monkeypatch.setattr(weekly_summary, "_retry_after", 0.0)
    tries = []

    def down(self, sender, recipients, msg):
        tries.append(1)
        raise smtplib.SMTPServerDisconnected("down")

    monkeypatch.setattr(MailServer, "send", down)
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_last_summary(_at("2026-12-14 09:00"))
    assert check_summary(app, now=_at("2026-12-21 08:05")) is False
    assert check_summary(app, now=_at("2026-12-21 08:35")) is False
    assert len(tries) == 1
    monkeypatch.setattr(MailServer, "send", lambda *a: None)
    assert check_summary(app, now=_at("2026-12-21 09:06")) is True
