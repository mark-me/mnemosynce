"""The weekly summary: the runs of a week, per task, with every run that
went wrong listed in full.

It is sent when ``email_when`` is ``weekly``; the web app decides when (see
``web.weekly_summary``). A run in which something failed is emailed at once
as well, by the engine.
"""

from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .check_report import describe_checks
from .database import LogDB
from .email_report import Send, describe_notices, send_message


def _when(dt: float) -> str:
    """A time in the server's time zone, with its abbreviation."""
    return datetime.fromtimestamp(dt).astimezone().strftime("%Y-%m-%d %H:%M %Z")


def _failure(run: dict) -> str:
    """What went wrong in a failed run, in a line."""
    parts = []
    for step in run["failed_steps"]:
        reason = step["reason"]
        parts.append(f"the {step['step']} step failed" + (f": {reason}" if reason else ""))
    # Steps after a failed one are skipped, with a reason that says so; the
    # first one is what went wrong.
    line = parts[0] if parts else "the run failed"
    return line[0].upper() + line[1:]


def summarise(db: LogDB, tasks: list[str], start: float, end: float) -> dict:
    """The content of a summary of the runs from *start* up to *end*.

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
        gives it, with its ``id``), ``runs``, ``stopped``, ``start`` and ``end``.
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
            "last_success": _when(last) if last else "never",
            "ok": succeeded > 0 and succeeded + stopped == len(own),
        })

    # Interrupted runs are stored as runs and as notices: the notice says it.
    problems = [
        {"task": run["task"], "dt": run["dt"], "when": _when(run["dt"]), "text": _failure(run)}
        for run in runs
        if not (run["success"] or run["interrupted"] or run["stopped"])
    ]
    for notice, line in zip(notices := db.notices_between(start, end),
                            describe_notices(notices), strict=True):
        problems.append({**line, "dt": notice["dt"]})
    problems.sort(key=lambda problem: (problem["dt"], problem["task"]))

    checks = db.checks_between(start, end)
    return {
        "tasks": lines,
        "problems": problems,
        "checks": [{**line, "id": check["id"]}
                   for check, line in zip(checks, describe_checks(checks), strict=True)],
        "runs": len(runs),
        "stopped": sum(run["stopped"] for run in runs),
        "start": _when(start),
        "end": _when(end),
    }


def subject(summary: dict) -> str:
    """The subject line: whether all went well, in a few words."""
    if summary["problems"]:
        count = len(summary["problems"])
        return f"Weekly back-up summary · {count} problem{'s' if count > 1 else ''}"
    if not summary["runs"]:
        return "Weekly back-up summary · no runs"
    if summary["stopped"]:
        return (f"Weekly back-up summary · {summary['runs'] - summary['stopped']} succeeded, "
                f"{summary['stopped']} stopped")
    return f"Weekly back-up summary · all {summary['runs']} runs succeeded"


def compose(summary: dict, sender: str, recipient: str) -> MIMEMultipart:
    """The summary as an email, in HTML and plain text."""
    env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
                      autoescape=select_autoescape(["html"]), trim_blocks=True)
    message = MIMEMultipart("alternative")
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject(summary)
    for mime_subtype, name in (("plain", "summary_template.txt"),
                               ("html", "summary_template.html")):
        message.attach(MIMEText(env.get_template(name).render(**summary), mime_subtype))
    return message


def send_summary(
    db: LogDB, config: dict, send: Send, start: float, end: float
) -> bool:
    """Compose the summary of the runs from *start* up to *end* and send it
    to ``email_report``.

    Returns:
        bool: True when it was sent.
    """
    tasks = [task["name"] for task in config.get("tasks") or []
             if isinstance(task, dict) and "name" in task]
    summary = summarise(db, tasks, start, end)
    message = compose(summary, config["email_sender"], config["email_report"])
    sent = send_message(send, config["email_sender"], [config["email_report"]],
                        message.as_string(), "weekly summary")
    if sent and summary["checks"]:
        db.mark_checks_reported([check["id"] for check in summary["checks"]])
    return sent
