"""The web app's side of the mail server and the notifications: their
settings, from the app's configuration, and the From address, from ``backup_config.yml``."""

from pathlib import Path

import yaml

from backup_server.mail_server import (
    MAIL_SETTINGS,
    MailServer,
    MailSettingsError,
    find_mail_server,
    mail_server,
)
from backup_server.notify import NOTIFY_SETTINGS
from web.messages import stored


def mail_settings(app) -> dict[str, str]:
    """The mail server's settings, as the engine reads them from the environment."""
    return {name: app.config.get(name, "") or "" for name in MAIL_SETTINGS}


def notify_settings(app) -> dict[str, str]:
    """The settings of the notifications, as ``backup_server.notify`` reads them."""
    return {name: app.config.get(name, "") or "" for name in NOTIFY_SETTINGS}


def read_config(app) -> dict:
    """``backup_config.yml`` as a dict; empty when it is missing or not valid."""
    try:
        raw = yaml.safe_load(Path(app.config["CONFIG_PATH"]).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return raw if isinstance(raw, dict) else {}


def email_sender(app, config: dict | None = None) -> str:
    """The From address of the reports: ``email_sender`` of the configuration,
    or ``GMAIL_ADDRESS`` while there is no configuration yet."""
    sender = (read_config(app) if config is None else config).get("email_sender")
    return str(sender) if sender else app.config.get("GMAIL_ADDRESS", "")


def configured_server(app, sender: str) -> MailServer:
    """The mail server the app's settings describe.

    Raises:
        MailSettingsError: A setting is missing or not valid.
    """
    return mail_server(mail_settings(app), sender)


def find_configured_server(app, sender: str) -> tuple[MailServer | None, str | None]:
    """The mail server the app's settings describe, or what is wrong with them
    (``find_mail_server``): for a page that shows the problem, without an
    exception in between, in the language of the page."""
    server, problem = find_mail_server(mail_settings(app), sender)
    return server, stored(problem) or None


def server_label(app) -> str | None:
    """The mail server that is set, as a person reads it, such as
    ``smtp.gmail.com:465 (SSL)``; None while its settings are not complete."""
    try:
        return stored(configured_server(app, email_sender(app)).label)
    except MailSettingsError:
        return None
