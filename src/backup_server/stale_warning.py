"""The email that backups stopped, or started again.

``web.stale`` decides when; this composes it.
"""

from email.mime.multipart import MIMEMultipart

from .email_message import make_message


def subject(late: list[dict], back: list[str]) -> str:
    """The subject line: the late tasks first, as they need doing something."""
    if len(late) == 1:
        return f"Backups stopped: {late[0]['task']} — {late[0]['text'].lower()}"
    if late:
        return f"Backups stopped: {len(late)} tasks have had no successful backup for days"
    return f"Backups back: {', '.join(back)}"


def compose(late: list[dict], back: list[str], sender: str, recipients: list[str]) -> MIMEMultipart:
    """The email, in HTML and plain text.

    Args:
        late: Per late task ``task``, ``text``, ``days`` and ``limit``.
        back: The tasks that had a successful run again.
        recipients: The To address, then the copy for the admin, if any.
    """
    return make_message("stale", subject(late, back), sender, recipients, late=late, back=back)
