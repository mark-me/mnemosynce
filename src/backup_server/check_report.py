"""How a check of a snapshot is told in an email.

A check that finds a fault is emailed at once (``compose``); every check
that ended is in the next report of a run, or in the weekly summary
(``describe_checks``), whatever it found.
"""

from email.mime.multipart import MIMEMultipart

from .check import (
    ADDED,
    CHANGED,
    DAMAGED,
    DIFFERENT,
    EXTRA,
    MISSING,
    REMOTE,
    REMOVED,
    UNREADABLE,
)
from .email_message import make_message
from .language import N_, _, ngettext, unix_moment
from .messages import translated
from .notify import Notification

# How many differences an email lists by path, per check; the history has them all
LISTED_IN_EMAIL = 50

# What a difference is, before its path
_KINDS = {
    # i18n: a file that is in the snapshot, and not in the other copy
    MISSING: N_("missing"),
    # i18n: a file that is in the other copy, and not in the snapshot
    EXTRA: N_("extra"),
    # i18n: a file with other content in the other copy
    DIFFERENT: N_("different"),
    # i18n: a file whose content changed without a program writing it
    DAMAGED: N_("damaged"),
    # i18n: a file that changed in the source since the backup
    CHANGED: N_("changed"),
    # i18n: a file that is new in the source since the backup
    ADDED: N_("added"),
    # i18n: a file that is no longer in the source
    REMOVED: N_("removed"),
    # i18n: a file that is on the remote store and did not come back
    UNREADABLE: N_("not readable"),
}


def describe_checks(checks: list[dict]) -> list[dict]:
    """A line per check, for a report, a summary or a notification, in the language in use.

    Args:
        checks: From ``LogDB.unreported_checks`` or ``LogDB.checks_between``.

    Returns:
        Per check ``task``, ``snapshot``, ``against`` (in words), ``when``,
        ``ok`` (it compared everything and found no fault), ``monthly`` and
        ``text``: what it found, or why it did not complete.
    """
    lines = []
    for check in checks:
        lines.append({
            "task": check["task"],
            "snapshot": check["snapshot"],
            "against": _("the remote store") if check["against"] == REMOTE else _("the source"),
            "when": unix_moment(check["dt_start"]),
            "ok": bool(check["success"]),
            "monthly": bool(check.get("monthly")),
            "text": translated(check.get("message")),
        })
    return lines


def listed(differences: list[dict]) -> list[dict]:
    """The differences that an email lists, each with what it is in the language in use."""
    return [{"kind": _(_KINDS.get(one["kind"], one["kind"])), "path": one["path"]}
            for one in differences[:LISTED_IN_EMAIL]]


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
        which = {"task": c["task"], "snapshot": c["snapshot"]}
        if not faults:
            return _("Snapshot check could not be done: %(task)s %(snapshot)s", **which)
        if c["against"] == REMOTE:
            return ngettext(
                "Snapshot check: %(num)s difference with the remote store in %(task)s %(snapshot)s",
                "Snapshot check: %(num)s differences with the remote store in %(task)s "
                "%(snapshot)s", c["faults"], **which)
        return ngettext("Snapshot check: %(num)s damaged file in %(task)s %(snapshot)s",
                        "Snapshot check: %(num)s damaged files in %(task)s %(snapshot)s",
                        c["faults"], **which)
    if faults:
        return _("Snapshot check: differences in %(count)s of %(total)s snapshots",
                 count=len(faults), total=len(checks))
    return ngettext("Snapshot check could not be done for %(num)s snapshot",
                    "Snapshot check could not be done for %(num)s snapshots", len(checks))


def notice(checks: list[dict]) -> Notification:
    """The notification about *checks* (statuses of ``Check.run``)."""
    return Notification("check", subject(checks), tuple(
        f"{line['task']} {line['snapshot']}: {line['text']}"
        for line in describe_checks(checks)))


def compose(checks: list[dict], sender: str, recipients: list[str]) -> MIMEMultipart:
    """The email about *checks* (statuses of ``Check.run``), in HTML and plain text.

    Args:
        recipients: The To address, then the copy for the admin, if any.
    """
    lines = []
    for check, line in zip(checks, describe_checks(checks), strict=True):
        differences = check.get("differences") or []
        lines.append({**line, "differences": listed(differences),
                      "unlisted": max(0, len(differences) - LISTED_IN_EMAIL)
                      + (check.get("more") or 0)})
    return make_message("check", subject(checks), sender, recipients, checks=lines)
