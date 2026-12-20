"""The email that backups stopped, or started again.

``web.stale`` decides when; this composes it.
"""

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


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
    env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
                      autoescape=select_autoescape(["html"]), trim_blocks=True)
    message = MIMEMultipart("alternative")
    message["From"] = sender
    message["To"] = recipients[0]
    if len(recipients) > 1:
        message["CC"] = ", ".join(recipients[1:])
    message["Subject"] = subject(late, back)
    for mime_subtype, name in (("plain", "stale_template.txt"), ("html", "stale_template.html")):
        message.attach(MIMEText(env.get_template(name).render(late=late, back=back), mime_subtype))
    return message
