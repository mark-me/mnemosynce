"""Tests for email_report.py."""

import smtplib
from email import message_from_string

import pytest

from backup_server.database import LogDB
from backup_server.email_report import EmailReport, enrich_task_status
from tests.helpers import make_step, make_task_status


def make_report(db: LogDB, send=None, app_log=None) -> EmailReport:
    return EmailReport(
        email_sender="sender@example.com",
        email_recipient="recipient@example.com",
        email_admin="admin@example.com",
        db_log=db,
        send=send or (lambda *a: None),
        app_log=app_log,
    )


# ---------------------------------------------------------------------------
# enrich_task_status (pure function — no faking needed)
# ---------------------------------------------------------------------------

def test_enrich_adds_elapsed_time(db):
    statuses = [make_task_status("photos", success=True)]
    enriched = enrich_task_status(statuses, db)
    assert "time_task_elapsed" in enriched[0]


def test_enrich_converts_timestamps_to_datetime(db):
    from datetime import datetime
    statuses = [make_task_status("photos", success=True)]
    enriched = enrich_task_status(statuses, db)
    assert isinstance(enriched[0]["dt_task_start"], datetime)
    assert isinstance(enriched[0]["dt_task_end"], datetime)


def test_enrich_fills_missing_steps(db):
    # Only the backup step ran
    statuses = [make_task_status("photos", success=False, steps=[make_step("backup", False)])]
    enriched = enrich_task_status(statuses, db)
    step_names = {s["step"] for s in enriched[0]["steps"]}
    assert step_names == {"backup", "retention", "sync"}


def test_enrich_does_not_duplicate_present_steps(db):
    statuses = [make_task_status("photos", success=True)]
    enriched = enrich_task_status(statuses, db)
    step_names = [s["step"] for s in enriched[0]["steps"]]
    assert len(step_names) == len(set(step_names))


def test_enrich_last_success_falls_back_to_task_end_when_no_history(db):
    statuses = [make_task_status("new-task", success=True)]
    enriched = enrich_task_status(statuses, db)
    assert enriched[0]["days_since_last_success"] == 0


def test_enrich_days_since_last_success_uses_db(db):
    # Store a run from 3 days ago
    old_status = make_task_status("photos", success=True)
    three_days = 3 * 24 * 3600
    old_status["dt_task_start"] -= three_days
    old_status["dt_task_end"] -= three_days
    for s in old_status["steps"]:
        s["dt_start"] -= three_days
        s["dt_end"] -= three_days
    db.add_task_run(old_status)

    current = make_task_status("photos", success=True)
    enriched = enrich_task_status([current], db)
    assert enriched[0]["days_since_last_success"] == pytest.approx(3, abs=1)


# ---------------------------------------------------------------------------
# _compose_mail
# ---------------------------------------------------------------------------

def test_compose_mail_subject_on_success(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    report = make_report(db, app_log=app_log)
    message = report._compose_mail([make_task_status("photos", success=True)])
    assert message["Subject"] == "Back-up succeeded"


def test_compose_mail_subject_on_failure(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    report = make_report(db, app_log=app_log)
    message = report._compose_mail([make_task_status("photos", success=False)])
    assert message["Subject"] == "Backup FAILED"


def test_compose_mail_cc_admin_on_failure(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    report = make_report(db, app_log=app_log)
    message = report._compose_mail([make_task_status("photos", success=False)])
    assert message["CC"] == "admin@example.com"


def test_compose_mail_no_cc_on_success(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    report = make_report(db, app_log=app_log)
    message = report._compose_mail([make_task_status("photos", success=True)])
    assert message["CC"] is None


def test_compose_mail_no_cc_when_admin_empty(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    report = EmailReport(
        email_sender="s@e.com",
        email_recipient="r@e.com",
        email_admin="",
        db_log=db,
        send=lambda *a: None,
        app_log=app_log,
    )
    message = report._compose_mail([make_task_status("photos", success=False)])
    assert message["CC"] is None


def test_compose_mail_ends_its_text_with_html_and_attaches_the_logs(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    step_log = tmp_path / "sync.log"
    step_log.write_text("rsync said this")
    report = make_report(db, app_log=app_log)
    message = message_from_string(report._compose_mail(
        [make_task_status("photos", False, [make_step("sync", False, step_log)])]).as_string())
    # A mail program shows the last form of the text it can, and lists what is next to the text
    assert message.get_content_type() == "multipart/mixed"
    text, *logs = message.get_payload()
    assert text.get_content_type() == "multipart/alternative"
    assert [part.get_content_type() for part in text.get_payload()] == ["text/plain", "text/html"]
    assert [(part.get_content_disposition(), part.get_filename()) for part in logs] == [
        ("attachment", "log.zip"), ("attachment", "sync.zip")]


# ---------------------------------------------------------------------------
# send_mail — captures outgoing calls via a fake send
# ---------------------------------------------------------------------------

def test_send_mail_sends_to_the_recipient(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    sent = []
    def capture(sender, recipients, message_str):
        sent.append({"sender": sender, "recipients": recipients, "msg": message_str})

    report = make_report(db, send=capture, app_log=app_log)
    assert report.send_mail([make_task_status("photos", success=True)]) is True
    assert len(sent) == 1
    assert sent[0]["sender"] == "sender@example.com"
    assert sent[0]["recipients"] == ["recipient@example.com"]


def test_a_failed_run_is_delivered_to_the_admin_too(db, tmp_path):
    """The admin's copy is a recipient, not only a CC header (#114)."""
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    sent = []
    report = make_report(db, send=lambda s, r, m: sent.append(r), app_log=app_log)
    report.send_mail([make_task_status("photos", success=False)])
    assert sent == [["recipient@example.com", "admin@example.com"]]


@pytest.mark.parametrize("error", [
    smtplib.SMTPAuthenticationError(535, b"not accepted"),
    smtplib.SMTPServerDisconnected("gone"),
    ConnectionRefusedError("refused"),
])
def test_a_report_that_cannot_be_sent_is_logged_not_raised(db, tmp_path, caplog, error):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")

    def fail(*args):
        raise error

    report = make_report(db, send=fail, app_log=app_log)
    assert report.send_mail([make_task_status("photos", success=True)]) is False
    assert type(error).__name__ in caplog.text


def test_send_mail_message_contains_subject(db, tmp_path):
    app_log = tmp_path / "log.json"
    app_log.write_text("{}")
    sent = []
    report = make_report(db, send=lambda s, r, m: sent.append(m), app_log=app_log)
    report.send_mail([make_task_status("photos", success=True)])
    assert "Back-up succeeded" in sent[0]


# ---------------------------------------------------------------------------
# _add_attachment
# ---------------------------------------------------------------------------

def test_add_attachment_zips_file(db, tmp_path):
    report = make_report(db)
    log_file = tmp_path / "test.log"
    log_file.write_text("log content")
    message = __import__("email.mime.multipart", fromlist=["MIMEMultipart"]).MIMEMultipart()
    report._add_attachment(message, log_file)
    zip_file = tmp_path / "test.zip"
    assert zip_file.exists()


def test_add_attachment_attaches_to_message(db, tmp_path):
    report = make_report(db)
    log_file = tmp_path / "test.log"
    log_file.write_text("log content")
    from email.mime.multipart import MIMEMultipart
    message = MIMEMultipart()
    report._add_attachment(message, log_file)
    # The message should now have one attachment
    attachments = [p for p in message.get_payload() if p.get_filename()]
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "test.zip"
