"""The language of the emails: each one word for word in English and Dutch, and who sends them
uses the ``language`` of the configuration.

``tests/emails`` has what each email says. After a change of a text, write them again and read what
is different::

    uv run --extra dev python -m tests.test_language_of_emails
"""
import io
import re
import zipfile
from email import message_from_string
from email.header import decode_header, make_header

import pytest
import yaml

import backup_server.main as main_module
from backup_server.config_problem import STATE_FILE, read_and_tell
from backup_server.database import LOCAL, REMOTE, LogDB
from backup_server.language import speaking
from backup_server.mail_server import MailServer
from tests.email_samples import DAY, FAULTS, FOLDER, FULL, NOW, SAMPLES, parts, says
from tests.helpers import COMPLETE, make_step, make_task_status
from web import store as store_module
from web import weekly_summary
from web.messages import stored
from web.monthly_check import tell_checks
from web.stale import check_stale
from web.store import check_one

MAIL = {"SMTP_HOST": "mail.example.com", "SMTP_PASSWORD": "pw"}


# Not every language: whoever improves a translation into another one has no files to write again
LANGUAGES = ("en", *COMPLETE)


def _file(name: str, code: str):
    return FOLDER / f"{name}.{code}.txt"


# --- every email, word for word -----------------------------------------------------


@pytest.mark.parametrize("code", LANGUAGES)
@pytest.mark.parametrize("name", SAMPLES)
def test_an_email_in_each_language(db, name, code):
    with speaking(code):
        message = SAMPLES[name](db)
    assert says(message) == _file(name, code).read_text(encoding="utf-8")
    for html in parts(message)[1:]:
        assert f'<html lang="{code}">' in html
    message.as_string().encode("ascii")     # as smtplib sends it


def test_there_is_no_file_too_many():
    assert {p.name for p in FOLDER.iterdir()} == {
        _file(name, code).name for name in SAMPLES for code in LANGUAGES}


def test_without_a_language_an_email_is_in_english(db):
    message = SAMPLES["local-store-full"](db)
    assert says(message) == _file("local-store-full", "en").read_text(encoding="utf-8")


# --- who sends them uses the setting ---------------------------------------------------


@pytest.fixture
def sent(monkeypatch):
    """The emails that were sent."""
    mails = []

    def keep(self, _sender, _recipients, message):
        mails.append(message_from_string(message))

    class _Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        sendmail = keep

    monkeypatch.setattr(MailServer, "send", keep)
    monkeypatch.setattr(MailServer, "connect", lambda self, timeout: _Connection())
    monkeypatch.setattr(MailServer, "log_in", lambda self, smtp: None)
    return mails


@pytest.fixture
def app_in(app):
    """The web app with an address and *language* in its configuration."""
    app.config.update(MAIL)

    def write(code, **settings):
        config = {"dir_backup_local": "/a", "dir_backup_remote": "/b",
                  "email_sender": "me@example.com", "email_report": "you@example.com",
                  "tasks": [{"name": "docs", "dir_source": "/s", "stale_after_days": 2}],
                  **settings, **({"language": code} if code else {})}
        app.config["CONFIG_PATH"].write_text(yaml.dump(config))
        return app
    return write


def _subjects(mails) -> list[str]:
    return [str(make_header(decode_header(m["Subject"]))) for m in mails]


@pytest.mark.parametrize("code, subjects, texts", [
    (None, ["Backups stopped: docs — no backup for 10 days",
            "Remote backup store almost full: full in about 5 days",
            "Snapshot check: 15 differences with the remote store in docs 2027-03-14",
            "Mnemosynce — connection test"],
     ["the limit is 2 days", "Free: 5.2 GB of 1.0 TB", "missing: notes.txt",
      "(STARTTLS), the mail server the reports go through"]),
    ("nl", ["Backups blijven uit: docs — al 10 dagen geen backup",
            "Externe opslag bijna vol: vol over ongeveer 5 dagen",
            "Controle van snapshot: 15 verschillen met de externe opslag in docs 2027-03-14",
            "Mnemosynce — verbindingstest"],
     ["de grens is 2 dagen", "Vrij: 5,2 GB van 1,0 TB", "ontbreekt: notes.txt",
      "(STARTTLS), de mailserver waar de rapporten ook langs gaan"]),
])
def test_what_the_web_app_sends_is_in_the_language(app_in, sent, monkeypatch, code, subjects,
                                                   texts):
    app = app_in(code)
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_stale_state("docs", NOW - 10 * DAY, None, None)
    assert check_stale(app, NOW)
    monkeypatch.setattr(store_module, "store", lambda *a, **k: {**FULL, "warning": True})
    assert check_one(app, REMOTE, NOW)
    assert tell_checks(app, [FAULTS])
    # The steps are for who looks at the page, the email is for who gets it
    steps = app.test_client().post("/connections/email", json={}).get_json()["steps"]
    assert steps[-1]["label"] == "Send test email to me@example.com"
    assert _subjects(sent) == subjects
    assert all(text in parts(mail)[0] for text, mail in zip(texts, sent, strict=True))


def test_the_store_as_the_web_app_counts_it_has_what_the_email_needs(app_in, sent):
    app = app_in("nl")
    with LogDB(str(app.config["DB_PATH"])) as db, db.db:
        for days in range(10, -1, -1):
            db._insert_space("docs", {
                "used": 1, "full_copies": 1, "store_size": 1_000_000_000_000,
                "store_free": 5_000_000_000 + days * 1_000_000_000,
                "dt_counted": NOW - days * DAY, "snapshots": []})
    assert check_one(app, LOCAL, NOW)
    text = parts(sent[0])[0]
    assert "Vrij: 5,0 GB van 1,0 TB" in text and "ongeveer 1,0 GB per dag" in text


@pytest.mark.parametrize("code, subject, last", [
    (None, "Weekly back-up summary · no runs", "last successful backup: never"),
    ("nl", "Weekoverzicht van je backups · geen backups", "laatste gelukte backup: nog nooit")])
def test_the_weekly_summary_is_in_the_language(app_in, sent, monkeypatch, caplog, code, subject,
                                               last):
    monkeypatch.setattr(weekly_summary, "_retry_after", 0.0)
    app = app_in(code, email_when="weekly")
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_last_summary(NOW - 14 * DAY)
    assert weekly_summary.check_summary(app, NOW)
    assert _subjects(sent) == [subject] and last in parts(sent[0])[0]
    assert "overzicht" not in caplog.text


def _attached(mail) -> dict[str, dict[str, bytes]]:
    """The files that are attached, with what each has in it."""
    found = {}
    for part in mail.get_payload():
        if part.get_content_maintype() == "application":
            with zipfile.ZipFile(io.BytesIO(part.get_payload(decode=True))) as packed:
                found[part.get_param("Name")] = {n: packed.read(n) for n in packed.namelist()}
    return found


WHY = "Remote destination not reachable: nas"
RSYNC = 'The step failed: rsync: [sender] send_files failed to open "/a": Permission denied (13)'


@pytest.mark.parametrize("code, subject, line", [
    (None, "Backup FAILED", f"docs, sync: {WHY}"),
    ("nl", "Backup MISLUKT", "docs, versturen: De externe opslag is niet bereikbaar: nas"),
    ("xx", "Backup FAILED", f"docs, sync: {WHY}")])
def test_the_report_is_in_the_language_and_the_attached_logs_are_not(
        app, tmp_path, sent, caplog, code, subject, line):
    """As ``main()`` does it, from the web UI and from the command line."""
    caplog.set_level("INFO")
    log, run = tmp_path / "sync.log", tmp_path / "run.json"
    log.write_text("rsync said this")
    run.write_text('{"message": "The sync failed"}')
    status = make_task_status("docs", False, [
        {**make_step("backup", False), "skip_reason": RSYNC},
        {**make_step("sync", False, log), "skip_reason": WHY}])
    config = {"email_sender": "me@example.com", "email_report": "you@example.com",
              "email_admin": "", "language": code}
    with LogDB(str(tmp_path / "log.db")) as db:
        main_module._report(config, MAIL, db, [status], run)
    assert _subjects(sent) == [subject]
    plain, html = parts(sent[0])
    assert line in plain and line.split(": ", 1)[1] in html
    assert "[sender] send_files failed to open" in plain
    assert _attached(sent[0]) == {"sync.zip": {"sync.log": b"rsync said this"},
                                  "run.zip": {"run.json": b'{"message": "The sync failed"}'}}
    assert "mislukt" not in caplog.text.lower() and "Sent back-up report" in caplog.text
    if code == "nl":        # the same words as in the web UI
        with app.test_request_context(headers={"Accept-Language": "nl"}):
            assert stored(WHY) in plain and stored(RSYNC) in plain


@pytest.mark.parametrize("code, subject, line, end", [
    ("nl", "Er kan geen backup draaien: er zit een fout in de configuratie",
     "- 'tasks' moet een lijst zijn", "Herstel dit in de webinterface"),
    ("xx", "No backup can run: the configuration has a mistake",
     "- 'tasks' must be a list", "Correct it in the web UI"),
])
def test_a_mistake_in_the_configuration_is_emailed_in_the_language_it_names(
        tmp_path, sent, caplog, code, subject, line, end):
    file = tmp_path / "backup_config.yml"
    file.write_text(yaml.dump({
        "language": code, "email_sender": "me@example.com", "email_report": "you@example.com",
        "dir_backup_local": "/a", "dir_backup_remote": "/b", "tasks": 5}))
    with pytest.raises(ValueError):
        read_and_tell(str(file), MAIL, tmp_path)
    assert _subjects(sent) == [subject]
    text = parts(sent[0])[0]
    assert text.startswith(f"{subject}.\n") and line in text and end in text
    # What was told, and the log, stay in English
    assert not re.search("configuratie|moet een lijst", (tmp_path / STATE_FILE).read_text()
                         + caplog.text)


if __name__ == "__main__":
    FOLDER.mkdir(exist_ok=True)
    for sample, make in SAMPLES.items():
        for each in LANGUAGES:
            with LogDB(":memory:") as empty, speaking(each):
                _file(sample, each).write_text(says(make(empty)), encoding="utf-8")
    print(f"{len(SAMPLES)} emails in {len(LANGUAGES)} languages")
