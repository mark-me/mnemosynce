"""The email and the notification that backups stopped, or started again.

``web.stale`` decides when; this composes them.
"""

from email.mime.multipart import MIMEMultipart

from .email_message import make_message
from .language import _, ngettext
from .notify import Notification


def late_text(days: int, copy_only: bool) -> str:
    """For how long a task is late, in the language in use.

    Args:
        copy_only: Only the copy on the remote store is; the backup itself succeeded since.
    """
    if copy_only:
        return ngettext("No copy on the remote store for %(num)s day",
                        "No copy on the remote store for %(num)s days", days)
    return ngettext("No backup for %(num)s day", "No backup for %(num)s days", days)


def _with_text(late: list[dict]) -> list[dict]:
    return [{**task, "text": late_text(task["days"], task["copy_only"])} for task in late]


def subject(late: list[dict], back: list[str]) -> str:
    """The subject line: the late tasks first, as they need doing something."""
    if len(late) == 1:
        text = late_text(late[0]["days"], late[0]["copy_only"])
        return _("Backups stopped: %(task)s — %(text)s", task=late[0]["task"], text=text.lower())
    if late:
        return ngettext("Backups stopped: %(num)s task has had no successful backup for days",
                        "Backups stopped: %(num)s tasks have had no successful backup for days",
                        len(late))
    return _("Backups back: %(tasks)s", tasks=", ".join(back))


def notice(late: list[dict], back: list[str]) -> Notification:
    """The notification, of the same tasks as ``compose``."""
    return Notification(
        "backups_stopped", subject(late, back),
        (*(f"{task['task']}: {task['text']}" for task in _with_text(late)),
         *(_("%(task)s: has a successful backup again", task=task) for task in back)),
        problem=bool(late))


def compose(late: list[dict], back: list[str], sender: str, recipients: list[str]) -> MIMEMultipart:
    """The email, in HTML and plain text.

    Args:
        late: Per late task ``task``, ``days``, ``copy_only`` and ``limit``.
        back: The tasks that had a successful run again.
        recipients: The To address, then the copy for the admin, if any.
    """
    return make_message("stale", subject(late, back), sender, recipients, late=_with_text(late),
                        back=back)
