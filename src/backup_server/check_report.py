"""How a check of a snapshot is told in an email.

A check that finds a fault is emailed at once (``compose``); every check
that ended is in the next report of a run, or in the weekly summary
(``describe_checks``), whatever it found.
"""

from datetime import datetime
from email.mime.multipart import MIMEMultipart

from .check import REMOTE
from .email_message import make_message

# How many differences an email lists by path, per check; the history has them all
LISTED_IN_EMAIL = 50


def describe_checks(checks: list[dict]) -> list[dict]:
    """A line per check, for a report or summary.

    Args:
        checks: From ``LogDB.unreported_checks`` or ``LogDB.checks_between``.

    Returns:
        Per check ``task``, ``snapshot``, ``against`` (in words), ``when``,
        ``ok`` (it compared everything and found no fault), ``monthly`` and
        ``text``: what it found, or why it did not complete.
    """
    return [{
        "task": check["task"],
        "snapshot": check["snapshot"],
        "against": "the remote store" if check["against"] == REMOTE else "the source",
        "when": datetime.fromtimestamp(check["dt_start"]).astimezone().strftime(
            "%Y-%m-%d %H:%M %Z"),
        "ok": bool(check["success"]),
        "monthly": bool(check.get("monthly")),
        "text": check.get("message") or "",
    } for check in checks]


def needs_email(check: dict) -> bool:
    """Whether a check is emailed at once: it found a fault, or the monthly
    check could not be done. A check a person stopped is not."""
    if check.get("stopped"):
        return False
    return bool(check.get("faults")) or (bool(check.get("monthly"))
                                          and not check.get("completed"))


def subject(checks: list[dict]) -> str:
    """The subject line: the snapshot and what was found, or how many checks."""
    faults = [c for c in checks if c.get("faults")]
    if len(checks) == 1:
        c = checks[0]
        if c.get("faults"):
            n = c["faults"]
            other = "the remote store" if c["against"] == REMOTE else "the source"
            what = (f"{n} difference{'s' if n > 1 else ''} with {other}" if c["against"] == REMOTE
                    else f"{n} damaged file{'s' if n > 1 else ''}")
            return f"Snapshot check: {what} in {c['task']} {c['snapshot']}"
        return f"Snapshot check could not be done: {c['task']} {c['snapshot']}"
    if faults:
        return f"Snapshot check: differences in {len(faults)} of {len(checks)} snapshots"
    return f"Snapshot check could not be done for {len(checks)} snapshots"


def compose(checks: list[dict], sender: str, recipients: list[str]) -> MIMEMultipart:
    """The email about *checks* (statuses of ``Check.run``), in HTML and plain text.

    Args:
        recipients: The To address, then the copy for the admin, if any.
    """
    lines = []
    for check, line in zip(checks, describe_checks(checks), strict=True):
        differences = check.get("differences") or []
        lines.append({**line, "differences": differences[:LISTED_IN_EMAIL],
                      "unlisted": max(0, len(differences) - LISTED_IN_EMAIL)
                      + (check.get("more") or 0)})
    return make_message("check", subject(checks), sender, recipients, checks=lines)
