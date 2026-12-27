"""The weekly summary: the runs of a week, per task, with every run that
went wrong listed in full.

It is sent when ``email_when`` is ``weekly``; the web app decides when (see
``web.weekly_summary``). A run in which something failed is emailed at once
as well, by the engine.
"""

from email.mime.multipart import MIMEMultipart

from .check_report import describe_checks
from .database import LogDB
from .email_message import make_message
from .email_report import Send, describe_notices, send_message
from .language import _, ngettext, of_config, speaking, unix_moment
from .messages import step_name, translated
from .trial_report import describe_trials


def _failure(run: dict) -> str:
    """What went wrong in a failed run, in a line."""
    if not run["failed_steps"]:
        return _("The run failed")
    # Steps after a failed one are skipped, with a reason that says so; the
    # first one is what went wrong.
    step = run["failed_steps"][0]
    name = step_name(step["step"])
    if step["reason"]:
        return _("The %(step)s step failed: %(reason)s", step=name,
                 reason=translated(step["reason"]))
    return _("The %(step)s step failed", step=name)


def summarise(db: LogDB, tasks: list[str], start: float, end: float) -> dict:
    """The content of a summary of the runs from *start* up to *end*, in the language in use.

    Args:
        db: The run history.
        tasks: The tasks of the configuration, in its order: each gets a line,
            also one that did not run at all.

    Returns:
        dict: ``tasks`` (per task ``name``, ``runs``, ``succeeded``,
        ``stopped`` (by a person: not a problem, not a success),
        ``last_success`` and ``ok``), ``problems`` (per run that failed, was
        interrupted or was missed: ``task``, ``when`` and ``text``, oldest
        first), ``checks`` (per check of a snapshot, as ``describe_checks``
        gives it, with its ``id``), ``trials`` (per trial of a restore, as
        ``describe_trials`` does), ``runs``, ``stopped``, ``start`` and ``end``.
    """
    runs = db.runs_between(start, end)
    names = list(tasks) + sorted({run["task"] for run in runs} - set(tasks))
    last_success = db.get_tasks_last_success()

    lines = []
    for name in names:
        own = [run for run in runs if run["task"] == name]
        succeeded = sum(run["success"] for run in own)
        stopped = sum(run["stopped"] for run in own)
        last = last_success.get(name)
        lines.append({
            "name": name,
            "runs": len(own),
            "succeeded": succeeded,
            "stopped": stopped,
            # i18n: when the last backup of a task succeeded: it never did
            "last_success": unix_moment(last) if last else _("never"),
            "ok": succeeded > 0 and succeeded + stopped == len(own),
        })

    # Interrupted runs are stored as runs and as notices: the notice says it.
    problems = [
        {"task": run["task"], "dt": run["dt"], "when": unix_moment(run["dt"]),
         "text": _failure(run)}
        for run in runs
        if not (run["success"] or run["interrupted"] or run["stopped"])
    ]
    for notice, line in zip(notices := db.notices_between(start, end),
                            describe_notices(notices), strict=True):
        problems.append({**line, "dt": notice["dt"]})
    problems.sort(key=lambda problem: (problem["dt"], problem["task"]))

    checks = db.checks_between(start, end)
    trials = db.trials.between(start, end)
    return {
        "tasks": lines,
        "problems": problems,
        "checks": [{**line, "id": check["id"]}
                   for check, line in zip(checks, describe_checks(checks), strict=True)],
        "trials": [{**line, "id": trial["id"]}
                   for trial, line in zip(trials, describe_trials(trials), strict=True)],
        "runs": len(runs),
        "stopped": sum(run["stopped"] for run in runs),
        "start": unix_moment(start),
        "end": unix_moment(end),
    }


def subject(summary: dict) -> str:
    """The subject line: whether all went well, in a few words."""
    if summary["problems"]:
        return ngettext("Weekly back-up summary · %(num)s problem",
                        "Weekly back-up summary · %(num)s problems", len(summary["problems"]))
    if not summary["runs"]:
        return _("Weekly back-up summary · no runs")
    if summary["stopped"]:
        return _("Weekly back-up summary · %(count)s succeeded, %(stopped)s stopped",
                 count=summary["runs"] - summary["stopped"], stopped=summary["stopped"])
    return ngettext("Weekly back-up summary · %(num)s run succeeded",
                    "Weekly back-up summary · all %(num)s runs succeeded", summary["runs"])


def compose(summary: dict, sender: str, recipient: str) -> MIMEMultipart:
    """The summary as an email, in HTML and plain text."""
    return make_message("summary", subject(summary), sender, [recipient], **summary)


def send_summary(
    db: LogDB, config: dict, send: Send, start: float, end: float
) -> bool:
    """Compose the summary of the runs from *start* up to *end* and send it
    to ``email_report``, in the language of *config*.

    Returns:
        bool: True when it was sent.
    """
    tasks = [task["name"] for task in config.get("tasks") or []
             if isinstance(task, dict) and "name" in task]
    with speaking(of_config(config)):
        summary = summarise(db, tasks, start, end)
        message = compose(summary, config["email_sender"], config["email_report"])
    sent = send_message(send, config["email_sender"], [config["email_report"]],
                        message.as_string(), "weekly summary")
    if sent:
        db.mark_checks_reported([check["id"] for check in summary["checks"]])
        db.trials.mark_reported([trial["id"] for trial in summary["trials"]])
    return sent
