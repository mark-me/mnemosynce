"""The email that a store, local or remote, is filling up, or has room again.

``web.store`` decides when; this composes it.
"""

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


def subject(which: str, store: dict | None) -> str:
    """The subject line: when the store will be full, or that it has room."""
    name = f"{which.capitalize()} backup store"
    if store is None:
        return f"{name} has room again"
    return f"{name} almost full: full in about {store['days_left']} days"


def compose(which: str, store: dict | None, sender: str,
            recipients: list[str]) -> MIMEMultipart:
    """The email, in HTML and plain text.

    Args:
        which: The store, ``local`` or ``remote``.
        store: The store as ``web.store.store()`` gives it, with display
            texts, when it fills up; None when it has room again.
        recipients: The To address, then the copy for the admin, if any.
    """
    env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
                      autoescape=select_autoescape(["html"]), trim_blocks=True)
    message = MIMEMultipart("alternative")
    message["From"] = sender
    message["To"] = recipients[0]
    if len(recipients) > 1:
        message["CC"] = ", ".join(recipients[1:])
    message["Subject"] = subject(which, store)
    for mime_subtype, name in (("plain", "store_template.txt"), ("html", "store_template.html")):
        text = env.get_template(name).render(which=which, store=store)
        message.attach(MIMEText(text, mime_subtype))
    return message
