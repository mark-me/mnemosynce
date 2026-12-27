"""How an email of Mnemosynce is made: from its two templates, in plain text and in HTML, in the
language in use (``language.speaking``)."""

from email.message import EmailMessage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .language import FOLDER, _, language, translations
from .messages import translated

TEMPLATES = Path(__file__).parent / "templates"


def _environment(**options) -> Environment:
    """What reads the templates, with their texts in the language in use now."""
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), extensions=["jinja2.ext.i18n"],
                      autoescape=select_autoescape(["html"]), **options)
    env.install_gettext_translations(translations(FOLDER, language()), newstyle=True)
    env.globals["language"] = language()
    return env


def both_parts(template: str, values: dict, **options) -> MIMEMultipart:
    """The text of an email as plain text and as HTML, from ``<template>_template.txt`` and
    ``.html``. The HTML is last: of these parts a mail program shows the last one it can.

    Args:
        options: For the Jinja2 environment.
    """
    env = _environment(**options)
    parts = MIMEMultipart("alternative")
    for mime_subtype, suffix in (("plain", "txt"), ("html", "html")):
        text = env.get_template(f"{template}_template.{suffix}").render(**values)
        parts.attach(MIMEText(text, mime_subtype))
    return parts


def make_message(template: str, subject: str, sender: str, recipients: list[str],
                 **values) -> MIMEMultipart:
    """The email of ``<template>_template.txt`` and ``.html``, filled in with *values*.

    Args:
        recipients: The To address, then the copy for the admin, if any.
    """
    message = both_parts(template, values, trim_blocks=True)
    message["From"] = sender
    message["To"] = recipients[0]
    if len(recipients) > 1:
        message["CC"] = ", ".join(recipients[1:])
    message["Subject"] = subject
    return message


def trial_email(server: str, sender: str, recipient: str) -> EmailMessage:
    """The email that shows that email works.

    Args:
        server: The mail server it is sent through, as ``MailServer.label``.
    """
    message = EmailMessage()
    message["From"], message["To"] = sender, recipient
    message["Subject"] = _("Mnemosynce — connection test")
    message.set_content("\n\n".join([
        _("This is a test email from your Mnemosynce web UI."),
        _("It was sent through %(server)s, the mail server the reports go through.",
          server=translated(server))]) + "\n")
    return message
