"""The notification about a run that failed. The email about it is ``email_report``."""

from .email_report import describe_notices, step_failed
from .language import _, ngettext
from .messages import step_name
from .notify import Notification


def failed_run(lst_task_status: list, notices: list) -> Notification:
    """The notification about a run that failed, or earlier runs that were
    interrupted or missed (``email_report.run_failed``).

    To be made before the email report is, which adds the steps that did not
    run to *lst_task_status*.
    """
    lines, failed = [], []
    for status in lst_task_status:
        step = next((s["step"] for s in status["steps"] if step_failed(s)), None)
        if step or not status["success"]:
            failed.append(status["name"])
            lines.append(_("%(task)s: the %(step)s step failed", task=status["name"],
                           step=step_name(step)) if step
                         else _("%(task)s: the backup failed", task=status["name"]))
    earlier = describe_notices(notices)
    lines += [f"{notice['task']}: {notice['text']}" for notice in earlier]
    if len(failed) == 1:
        title = _("Backup failed: %(task)s", task=failed[0])
    elif failed:
        title = ngettext("Backup failed: %(num)s task", "Backup failed: %(num)s tasks",
                         len(failed))
    elif len(earlier) == 1:
        title = _("Backup did not complete: %(task)s", task=earlier[0]["task"])
    else:
        title = ngettext("%(num)s earlier backup run did not complete",
                         "%(num)s earlier backup runs did not complete", len(earlier))
    return Notification("run_failed", title, tuple(lines))
