"""The emails that are sent on their own: backups that stopped, a store that fills up, a check with
a fault and the weekly summary. What they have in common, whoever writes them (#289)."""

import pytest

from backup_server import (
    check_report,
    stale_warning,
    store_warning,
    trial_report,
    weekly_summary,
)

NAME = "<b>docs</b>"
STORE = {"days_left": 5, "free": 5_000_000, "size": 9_000_000_000, "pace": 1_000_000.4,
         "window_days": 30, "backups": 5_000_000_000, "other": 3_000_000_000}
CHECK = {"task": NAME, "snapshot": "2026-01-01", "against": "remote", "dt_start": 1767225600.0,
         "success": False, "faults": 1, "completed": True, "message": "1 difference"}
TRIAL = {"task": NAME, "dt_start": 1767225600.0, "success": False, "faults": 1, "completed": True,
         "monthly": False, "message": "1 difference"}
MAILS = {
    "late": ("Backup warning", lambda to: stale_warning.compose(
        [{"task": NAME, "copy_only": False, "days": 3, "limit": 2}], [], "me@x", to)),
    "back": ("Backup warning", lambda to: stale_warning.compose([], [NAME], "me@x", to)),
    "store": ("Backup warning", lambda to: store_warning.compose("local", STORE, "me@x", to)),
    "check": ("Snapshot check", lambda to: check_report.compose([CHECK], "me@x", to)),
    "trial": ("Trial of a restore", lambda to: trial_report.compose([TRIAL], "me@x", to)),
}
every_mail = pytest.mark.parametrize("kind, compose", MAILS.values(), ids=MAILS)


def _parts(message) -> tuple[str, str]:
    assert [part.get_content_type() for part in message.get_payload()] \
        == ["text/plain", "text/html"]
    return tuple(part.get_payload(decode=True).decode() for part in message.get_payload())


@every_mail
def test_who_gets_it(kind, compose):
    alone, copied = compose(["you@x"]), compose(["you@x", "admin@x"])
    assert (alone["From"], alone["To"], alone["CC"]) == ("me@x", "you@x", None)
    assert (copied["To"], copied["CC"]) == ("you@x", "admin@x")
    assert alone["Subject"] and alone["Subject"] == copied["Subject"]


@pytest.mark.parametrize("which", ["late", "back", "check", "trial"])  # the store has no name
def test_a_name_is_escaped_in_the_html_only(which):
    _, compose = MAILS[which]
    plain, html = _parts(compose(["you@x"]))
    assert NAME in plain and NAME not in html and "&lt;b&gt;docs&lt;/b&gt;" in html


@every_mail
def test_it_looks_like_the_others(kind, compose):
    _, html = _parts(compose(["you@x"]))
    assert html.startswith("<!DOCTYPE html>") and html.rstrip().endswith("</html>")
    assert f'font-size:12px;">{kind}</span>' in html
    assert "Hi there," in html and "your backup is in good hands" in html
    assert "{%" not in html and "{#" not in html


def test_the_summary_looks_like_the_others(db):
    message = weekly_summary.compose(
        weekly_summary.summarise(db, [NAME], 1_000_000.0, 1_600_000.0), "me@x", "you@x")
    assert (message["To"], message["CC"]) == ("you@x", None)
    plain, html = _parts(message)
    assert NAME in plain and NAME not in html
    assert 'font-size:12px;">Weekly summary</span>' in html and "Hi there," in html
