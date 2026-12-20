"""The email that the local store is filling up, or has room again.

``web.store`` decides when; this composes it.
"""

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


def subject(store: dict | None) -> str:
    """The subject line: when the store will be full, or that it has room."""
    if store is None:
        return "Backup store has room again"
    return f"Backup store almost full: full in about {store['days_left']} days"


def compose(store: dict | None, sender: str, recipients: list[str]) -> MIMEMultipart:
    """The email, in HTML and plain text.

    Args:
        store: The local store as ``web.store.local_store()`` gives it, with
            display texts, when it fills up; None when it has room again.
        recipients: The To address, then the copy for the admin, if any.
    """
    env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
                      autoescape=select_autoescape(["html"]), trim_blocks=True)
    message = MIMEMultipart("alternative")
    message["From"] = sender
    message["To"] = recipients[0]
    if len(recipients) > 1:
        message["CC"] = ", ".join(recipients[1:])
    message["Subject"] = subject(store)
    for mime_subtype, name in (("plain", "store_template.txt"), ("html", "store_template.html")):
        message.attach(MIMEText(env.get_template(name).render(store=store), mime_subtype))
    return message
