"""How an email of Mnemosynce is made: from its two templates, in plain text and in HTML."""

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATES = Path(__file__).parent / "templates"


def make_message(template: str, subject: str, sender: str, recipients: list[str],
                 **values) -> MIMEMultipart:
    """The email of ``<template>_template.txt`` and ``.html``, filled in with *values*.

    Args:
        recipients: The To address, then the copy for the admin, if any.
    """
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)),
                      autoescape=select_autoescape(["html"]), trim_blocks=True)
    message = MIMEMultipart("alternative")
    message["From"] = sender
    message["To"] = recipients[0]
    if len(recipients) > 1:
        message["CC"] = ", ".join(recipients[1:])
    message["Subject"] = subject
    for mime_subtype, suffix in (("plain", "txt"), ("html", "html")):
        text = env.get_template(f"{template}_template.{suffix}").render(**values)
        message.attach(MIMEText(text, mime_subtype))
    return message
