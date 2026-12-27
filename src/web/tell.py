"""Telling the owner about a warning, by email and with a notification.

The checks for late backups, a store that fills up and a snapshot with a fault
decide when something is worth telling; this sends it, both ways when both are
set. One does not wait for the other: when the email cannot be sent the
notification says so, and the warning counts as told when either got through,
so it is repeated when the next one is due and not at every check.
"""

import logging
from collections.abc import Callable
from email.message import Message

from backup_server.config_file import email_addresses
from backup_server.email_report import send_message
from backup_server.language import of_config, speaking
from backup_server.mail_server import MailSettingsError
from backup_server.notify import Notification, find_notifier, notify
from web.config_file import read_config
from web.mail import configured_server, notify_settings
from web.messages import stored

logger = logging.getLogger(__name__)


def tell(app, config: dict, what: str, compose: Callable[[str, list[str]], Message],
         notice: Callable[[], Notification]) -> bool:
    """Email a warning to ``email_report`` and ``email_admin``, and send its
    notification, both in the language of *config*.

    Args:
        config: The configuration, which has the addresses.
        what: What it is about, for the log, such as "late backups".
        compose: Makes the email from the sender and the recipients.
        notice: Makes the notification.

    Returns:
        bool: True when the email or the notification was sent.
    """
    addresses = email_addresses(config)
    language = of_config(config)
    with speaking(language):
        note = notice()
    emailed = False
    if addresses is not None:
        emailed = _email(app, config, addresses, what, compose, language)
        if not emailed:
            note = note.without_email()
    elif find_notifier(notify_settings(app)) == (None, None):
        logger.info("Nobody is told about %s: neither email nor notifications are set", what)
        return False
    return notify(notify_settings(app), note) or emailed


def _email(app, config: dict, addresses: tuple[str, str], what: str,
           compose: Callable[[str, list[str]], Message], language: str) -> bool:
    """Send the email; True when it was sent."""
    sender, report = addresses
    if not sender or not report:
        logger.error("Cannot email about %s: email_sender or email_report is not set", what)
        return False
    try:
        server = configured_server(app, sender)
    except MailSettingsError as exc:
        logger.error("Could not email about %s: %s", what, exc)
        return False
    recipients = [report]
    admin = config.get("email_admin")
    if admin and admin != report:
        recipients.append(str(admin))
    with speaking(language):
        message = compose(sender, recipients)
    return send_message(server.send, sender, recipients, message.as_string(), what)


def nobody_told(app) -> str | None:
    """What the dashboard warns of when a failure would not reach the owner as
    set: ``"nowhere"`` when neither email nor notifications are set, or what
    is wrong with the settings of the notifications; None when neither."""
    notifier, problem = find_notifier(notify_settings(app))
    if problem:
        return stored(problem)
    if notifier is None and (config := read_config(app)) and email_addresses(config) is None:
        return "nowhere"
    return None
