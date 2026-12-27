"""How a trial of a restore is told in an email and a notification, as a check is
(``check_report``): one that failed at once (``compose``, ``notice``), and every one that ended in
the next report of a run or in the weekly summary (``describe_trials``).
"""

from email.mime.multipart import MIMEMultipart

from .check_report import listed
from .email_message import make_message
from .language import _, ngettext, unix_moment
from .messages import translated
from .notify import Notification
from .sqlite_trial import FAILED


def about(trial: dict) -> str:
    """What was tried, in words: the task, or the copy of the settings."""
    return trial.get("task") or _("The copy of the settings")


def describe_trials(trials: list[dict]) -> list[dict]:
    """A line per trial, for a report, a summary or a notification, in the language in use.

    Args:
        trials: Statuses of ``TrialRun.run``, or from ``LogDB.trials``.

    Returns:
        Per trial ``what`` was tried, ``when``, ``ok``, ``monthly`` and ``text``: what came back,
        or why it did not complete.
    """
    return [{"what": about(trial), "when": unix_moment(trial["dt_start"]),
             "ok": bool(trial["success"]), "monthly": bool(trial["monthly"]),
             "text": translated(trial["message"])} for trial in trials]


def failed_databases(trial: dict) -> list[str]:
    """What is said of each database that failed, in the language in use."""
    return [translated(one["message"]) for one in trial.get("databases") or []
            if one["state"] in FAILED]


def subject(trials: list[dict]) -> str:
    """The subject line: what did not come back well, or how many."""
    faults = [trial for trial in trials if trial["faults"]]
    if len(trials) == 1:
        return _("Trial of a restore failed: %(what)s", what=about(trials[0])) if faults \
            else _("Trial of a restore could not be done: %(what)s", what=about(trials[0]))
    if faults:
        return ngettext("%(num)s trial of a restore failed", "%(num)s trials of a restore failed",
                        len(faults))
    return ngettext("%(num)s trial of a restore could not be done",
                    "%(num)s trials of a restore could not be done", len(trials))


def notice(trials: list[dict]) -> Notification:
    """The notification about *trials* that failed."""
    return Notification("trial", subject(trials), tuple(
        f"{line['what']}: {line['text']}" for line in describe_trials(trials)))


def compose(trials: list[dict], sender: str, recipients: list[str]) -> MIMEMultipart:
    """The email about *trials* that failed, in HTML and plain text.

    Args:
        recipients: The To address, then the copy for the admin, if any.
    """
    lines = [{**line, "databases": failed_databases(trial),
              "differences": listed(trial.get("differences") or [])}
             for trial, line in zip(trials, describe_trials(trials), strict=True)]
    return make_message("trial", subject(trials), sender, recipients, trials=lines)
