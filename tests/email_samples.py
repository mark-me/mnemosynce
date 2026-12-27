"""One of every email that is sent, in its variants, made of the same data every
time. ``tests/emails`` has what each says, per language; see ``test_language_of_emails.py``."""
from datetime import datetime
from email.message import Message
from html import unescape
from pathlib import Path
from re import S, sub

from backup_server import (
    check_report,
    config_problem,
    stale_warning,
    store_warning,
    trial_report,
    weekly_summary,
)
from backup_server.database import LOCAL, REMOTE, LogDB
from backup_server.email_message import trial_email
from backup_server.email_report import EmailReport
from backup_server.stop import PREVIOUS_FAILED
from tests.helpers import make_step, make_task_status

FOLDER = Path(__file__).parent / "emails"
NOW = datetime(2027, 3, 14, 21, 40).timestamp()
DAY = 86400.0
TO = ("me@example.com", ["you@example.com"])

LATE = {"task": "docs", "days": 3, "limit": 2, "copy_only": False}
COPY_LATE = {"task": "nas", "days": 9, "limit": 7, "copy_only": True}
FULL = {"days_left": 5, "free": 5_200_000_000, "size": 1_000_000_000_000, "pace": 1.1e9,
        "backups": 800_000_000_000, "other": 194_800_000_000, "window_days": 30}
FAULTS = {"task": "docs", "snapshot": "2027-03-14", "against": "remote", "dt_start": NOW,
          "success": False, "faults": 15, "completed": True, "monthly": True, "more": 12,
          "message": "15 differences: 1 missing, 1 extra, 1 different (the first 3 listed) with "
                     "the remote store; 1,234 files, 1.2 GB read",
          "differences": [{"path": "notes.txt", "kind": "missing"},
                          {"path": "old.txt", "kind": "extra"},
                          {"path": "a b.txt", "kind": "different"}]}
DAMAGED = {"task": "docs", "snapshot": "2027-03-13", "against": "source", "dt_start": NOW,
           "success": False, "faults": 1, "completed": True,
           "message": "Against the source: 1 damaged file; 3 changed, added or removed since the "
                      "backup; 1,234 files, 1.2 GB read",
           "differences": [{"path": "photo.jpg", "kind": "damaged"},
                           {"path": "new.txt", "kind": "added"},
                           {"path": "diary.txt", "kind": "changed"},
                           {"path": "gone.txt", "kind": "removed"}]}
NOT_DONE = {**FAULTS, "faults": 0, "completed": False, "differences": [], "more": 0,
            "message": "ssh: connect to host nas port 22: No route to host"}
TRIED = {"task": "docs", "dt_start": NOW, "success": True, "completed": True, "stopped": False,
         "nothing": False, "faults": 0, "monthly": True, "differences": [], "databases": [],
         "message": "20 files came back from snapshot 2027-03-14, all the same as here"}
TRIAL_FAILED = {
    **TRIED, "task": "photos", "success": False, "faults": 2,
    "message": "Tried 20 files of snapshot 2027-03-14: 1 difference: 1 missing; "
               "2 databases: 1 damaged, 1 sound",
    "differences": [{"path": "a b.jpg", "kind": "missing"}],
    "databases": [
        {"path": "albums.db", "state": "damaged", "message":
         "albums.db is damaged: database disk image is malformed. This can happen when a database "
         "is copied while its app uses it: let the task make a copy of it before the backup, or "
         "leave it out if it does not matter."},
        {"path": "tags.db", "state": "sound",
         "message": "tags.db opens and is sound: 3 tables, 1.2 MB"}]}
SETTINGS_TRIED = {**TRIED, "task": "", "success": False, "completed": False,
                  "message": NOT_DONE["message"]}


def _run(db: LogDB, name: str, start: float, **changes) -> None:
    status = {**make_task_status(name, changes.get("success", True)), **changes}
    status["dt_task_start"], status["dt_task_end"] = start, start + 60
    for step in status["steps"]:
        step["dt_start"] = start
    db.add_task_run(status)


def _tried(db: LogDB, *trials: dict) -> None:
    for trial in trials:
        started = db.trials.start(trial["task"], NOW - DAY, monthly=trial["monthly"])
        db.trials.end(started, {**trial, "dt_end": NOW - DAY + 60})


def _summary(db: LogDB) -> Message:
    return weekly_summary.compose(
        weekly_summary.summarise(db, ["docs", "photos"], NOW - 7 * DAY, NOW), *TO[:1], TO[1][0])


def _full_week(db: LogDB) -> Message:
    _run(db, "docs", NOW - 2 * DAY)
    _run(db, "docs", NOW - DAY, success=False, steps=[
        make_step("backup", True), make_step("retention", True),
        {**make_step("sync", False), "skip_reason": "Remote destination not reachable: nas"}])
    _run(db, "docs", NOW - DAY / 2, success=False, steps=[make_step("backup", False)])
    _run(db, "docs", NOW - DAY / 4, success=False, stopped=True)
    db.add_missed_run("photos", NOW - 3 * DAY, "down")
    for check in (FAULTS, {**DAMAGED, "faults": 0, "success": True, "differences": [],
                           "message": "The same as the source: 1,234 files, 1.2 GB "
                                      "read on both sides"}):
        started = db.start_check(check["task"], NOW - DAY, check["snapshot"], check["against"],
                                 monthly=check.get("monthly", False))
        db.end_check(started, {**check, "dt_end": NOW - DAY + 60})
    _tried(db, TRIED, TRIAL_FAILED, SETTINGS_TRIED)
    return _summary(db)


def _good_week(db: LogDB) -> Message:
    for days in (1, 2):
        _run(db, "docs", NOW - days * DAY)
    _run(db, "photos", NOW - DAY)
    _tried(db, TRIED)
    return _summary(db)


def _stopped_week(db: LogDB) -> Message:
    _run(db, "docs", NOW - DAY)
    _run(db, "photos", NOW - DAY, success=False, stopped=True)
    return _summary(db)


def _status(name: str, steps: list[tuple], minutes: int = 2) -> dict:
    """A run of a task that just ended; each step as its name, whether it succeeded, and why not."""
    status = make_task_status(name, all(ok for _name, ok, *_ in steps), [
        {**make_step(step, ok), "time_elapsed": "00:01:05",
         **({"skip_reason": why[0]} if why else {})} for step, ok, *why in steps])
    return {**status, "dt_task_start": NOW - 60 * minutes, "dt_task_end": NOW}


def _report(db: LogDB, statuses: list[dict], notices=(), checks=(), no_copy=None,
            trials=()) -> Message:
    return EmailReport(TO[0], TO[1][0], db, lambda *_: None, app_log=Path("no log to attach"),
                       )._compose_mail(statuses, list(notices), list(checks), no_copy, list(trials))


GOOD = [("backup", True), ("retention", True), ("sync", True)]


def _good_run(db: LogDB) -> Message:
    return _report(db, [_status("docs", GOOD), _status("photos", GOOD, minutes=75)])


def _good_run_after_a_missed_one(db: LogDB) -> Message:
    return _report(db, [_status("docs", GOOD)],
                   [{"kind": "missed", "task": "docs", "dt": NOW - DAY, "detail": "down"}])


def _good_run_without_a_copy(db: LogDB) -> Message:
    return _report(db, [_status("docs", GOOD)],
                   no_copy="The copy of the settings could not be sent to the remote store: "
                           "ssh: connect to host nas port 22: No route to host")


def _failed_run(db: LogDB) -> Message:
    _run(db, "photos", NOW - 5 * DAY)
    return _report(
        db,
        [_status("docs", [*GOOD[:2], ("sync", False, "Remote destination not reachable: nas")]),
         _status("photos", [
             ("backup", False, 'The step failed: rsync: [sender] send_files failed to open '
                               '"/data/a & b.jpg": Permission denied (13)'),
             ("retention", False, PREVIOUS_FAILED)]),
         _status("music", GOOD)],
        [{"kind": "interrupted", "task": "music", "dt": NOW - DAY, "detail": "sync"},
         {"kind": "missed", "task": "photos", "dt": NOW - DAY, "detail": "busy"}],
        [FAULTS, {**DAMAGED, "faults": 0, "success": True,
                  "message": "The same as the source: 1,234 files, 1.2 GB read on both sides"}],
        trials=[TRIED, TRIAL_FAILED, SETTINGS_TRIED])


# By name: makes the email, with an empty history to fill for who needs one
SAMPLES = {
    "backups-stopped": lambda db: stale_warning.compose([LATE, COPY_LATE], ["pi"], *TO),
    "backup-stopped": lambda db: stale_warning.compose([LATE], [], *TO),
    "backups-back": lambda db: stale_warning.compose([], ["docs", "pi"], *TO),
    "local-store-full": lambda db: store_warning.compose(LOCAL, FULL, *TO),
    "local-store-room": lambda db: store_warning.compose(LOCAL, None, *TO),
    "remote-store-full": lambda db: store_warning.compose(REMOTE, FULL, *TO),
    "remote-store-room": lambda db: store_warning.compose(REMOTE, None, *TO),
    "check-faults": lambda db: check_report.compose([FAULTS, DAMAGED], *TO),
    "check-not-done": lambda db: check_report.compose([NOT_DONE], *TO),
    "trial-failed": lambda db: trial_report.compose([TRIAL_FAILED], *TO),
    "trials-failed": lambda db: trial_report.compose(
        [{**TRIAL_FAILED, "monthly": False}, SETTINGS_TRIED], *TO),
    "summary-problems": _full_week,
    "summary-good": _good_week,
    "summary-stopped": _stopped_week,
    "summary-nothing": _summary,
    "report-good": _good_run,
    "report-after-a-missed-run": _good_run_after_a_missed_one,
    "report-without-a-copy": _good_run_without_a_copy,
    "report-failed": _failed_run,
    "configuration": lambda db: config_problem.compose(
        config_problem.NOTHING_RUNS,
        ["'tasks' must be a list, in which each task starts with a dash (-).",
         "Missing entries ['dir_backup_remote'] in file 'backup_config.yml'"], *TO),
    "test": lambda db: trial_email("mail.example.com:587 (STARTTLS)", TO[0], TO[1][0]),
}


def parts(message: Message) -> list[str]:
    """The plain text of an email, and its HTML when it has one, without what is attached."""
    return [part.get_payload(decode=True).decode() for part in message.walk()
            if part.get_content_maintype() == "text"]


def says(message: Message) -> str:
    """What someone reads of an email: the subject, the plain text, and the text of its HTML."""
    plain, *html = parts(message)
    text = f"Subject: {message['Subject']}\n\n{plain.strip()}\n"
    for one in html:
        shown = unescape(sub(r"<[^>]+>", "", sub(r"<!--.*?-->|<br>", " ", one, flags=S)))
        lines = [" ".join(line.split()) for line in shown.splitlines()]
        text += "\n=== The HTML ===\n\n" + "\n".join(line for line in lines if line) + "\n"
    return text
