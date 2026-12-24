"""The mail server that reports go through.

The server is set in the environment, never in ``backup_config.yml``, as its
password must not be in the configuration file:

- ``SMTP_HOST``: the server. Without it reports go through Gmail, with the
  ``email_sender`` address as the login and ``GMAIL_PASSWORD`` (or the file
  ``GMAIL_PASSWORD_FILE`` names) as its app password, as before 0.7.0.
- ``SMTP_SECURITY``: ``ssl`` (a TLS connection from the start, usually port
  465), ``starttls`` (a plain connection that is upgraded, usually port 587),
  or ``none`` (not encrypted, usually port 25), which needs ``SMTP_LOGIN=none``
  so a password never goes over the network in the clear.
- ``SMTP_PORT``: the port; by default 465 for ``ssl``, 587 for ``starttls``
  and 25 for ``none``. Without ``SMTP_SECURITY``, port 465 means ``ssl`` and any
  other port ``starttls``.
- ``SMTP_USER``: the login; by default the ``email_sender`` address.
- ``SMTP_PASSWORD``, or ``SMTP_PASSWORD_FILE`` for a file that holds it.
- ``SMTP_LOGIN``: ``none`` for a server that takes mail without a login, such
  as a relay in the home network. Set on purpose, so a forgotten password is
  still reported as missing.
"""

import os
import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

# The environment variables of the mail server, which the web app copies from
# its own configuration (see ``config.BaseConfig``).
MAIL_SETTINGS = (
    "SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "SMTP_USER", "SMTP_PASSWORD",
    "SMTP_PASSWORD_FILE", "SMTP_LOGIN", "GMAIL_PASSWORD", "GMAIL_PASSWORD_FILE",
)

SECURITIES = ("ssl", "starttls", "none")
_DEFAULT_PORTS = {"ssl": 465, "starttls": 587, "none": 25}
_GMAIL_HOST = "smtp.gmail.com"
_TIMEOUT_SECONDS = 30


class MailSettingsError(ValueError):
    """The mail server's settings are missing or not valid."""


@dataclass(frozen=True)
class MailServer:
    """An SMTP server, and the login to send through it; ``user`` is empty for
    a server that is used without a login."""

    host: str
    port: int
    security: str
    user: str
    password: str = field(repr=False)

    @property
    def label(self) -> str:
        """The server as a person reads it, such as ``smtp.gmail.com:465 (SSL)``
        or ``relay.lan:25 (not encrypted, no login)``."""
        how = "not encrypted" if self.security == "none" else self.security.upper()
        return f"{self.host}:{self.port} ({how}{'' if self.user else ', no login'})"

    def connect(self, timeout: float = _TIMEOUT_SECONDS) -> smtplib.SMTP:
        """A connection to the server, encrypted unless ``security`` is
        ``none``, and not logged in yet.

        Raises:
            OSError, smtplib.SMTPException: The server cannot be reached, or
                does not offer the encryption that is set.
        """
        if self.security == "none":
            return smtplib.SMTP(self.host, self.port, timeout=timeout)
        context = ssl.create_default_context()
        if self.security == "ssl":
            return smtplib.SMTP_SSL(self.host, self.port, context=context, timeout=timeout)
        smtp = smtplib.SMTP(self.host, self.port, timeout=timeout)
        try:
            smtp.starttls(context=context)
        except BaseException:
            smtp.close()
            raise
        return smtp

    def log_in(self, smtp: smtplib.SMTP) -> None:
        """Log in on a connection of ``connect()``; nothing for a server that
        is used without a login.

        Raises:
            OSError, smtplib.SMTPException: The server refused the login.
        """
        if self.user:
            smtp.login(self.user, self.password)

    def send(self, sender: str, recipients: list[str], message: str) -> None:
        """Send a message to each of *recipients*.

        The server delivers to these addresses, whatever the headers of the
        message say: a copy (CC) is only sent when its address is one of them.

        Raises:
            OSError, smtplib.SMTPException: The message was not sent.
        """
        with self.connect() as smtp:
            self.log_in(smtp)
            smtp.sendmail(from_addr=sender, to_addrs=recipients, msg=message)


def unreadable_file(env: Mapping[str, str], name: str) -> str | None:
    """What is wrong with the file *name*_FILE names, when it is needed (*name*
    itself is not set) and cannot be read; None otherwise.

    Apart from ``read_secret``, so what is logged and shown never comes from
    where the secret is read. It says why in words of its own, not those of an
    exception, so it holds only what the settings say.
    """
    path_text = (env.get(f"{name}_FILE") or "").strip()
    if env.get(name) or not path_text:
        return None
    path = Path(path_text)
    if not path.exists():
        reason = "there is no such file"
    elif path.is_dir():
        reason = "it is a folder"
    elif not os.access(path, os.R_OK):
        reason = "Mnemosynce may not read it"
    else:
        try:
            path.read_text(encoding="utf-8")
            return None
        except (OSError, UnicodeError):
            reason = "it could not be read as text"
    return f"Cannot read {name}_FILE ({path_text}): {reason}."


def read_secret(env: Mapping[str, str], name: str) -> str:
    """The value of *name*, or else the content of the file *name*_FILE names;
    empty when neither is set, or the file cannot be read (``unreadable_file``
    says why)."""
    if value := env.get(name):
        return value
    path_text = (env.get(f"{name}_FILE") or "").strip()
    try:
        return Path(path_text).read_text(encoding="utf-8").strip() if path_text else ""
    except (OSError, UnicodeError):
        return ""


def find_mail_server(env: Mapping[str, str], sender: str) -> tuple[MailServer | None, str | None]:
    """The mail server the settings in *env* describe, or what is wrong with them.

    Args:
        env: The environment, or the web app's copy of the settings in it.
        sender: The ``email_sender`` address of the configuration: the login
            for Gmail, and for another server when ``SMTP_USER`` is not set.

    Returns:
        ``(server, None)``, or ``(None, problem)`` when a setting is missing
        or not valid, the problem saying which. It names settings and their
        values, never a password, and can be shown to the administrator.
    """
    host = (env.get("SMTP_HOST") or "").strip()
    login = (env.get("SMTP_LOGIN") or "").strip().lower()
    if login not in ("", "none"):
        return None, f"SMTP_LOGIN must be 'none' or not set, not '{env.get('SMTP_LOGIN')}'."
    if not host:
        if login:
            return None, "SMTP_LOGIN is 'none' without SMTP_HOST: Gmail needs a login."
        if problem := unreadable_file(env, "GMAIL_PASSWORD"):
            return None, problem
        password = read_secret(env, "GMAIL_PASSWORD")
        if not password:
            return None, ("No mail server is set: set SMTP_HOST and SMTP_PASSWORD, "
                          "or GMAIL_PASSWORD to send through Gmail.")
        return MailServer(_GMAIL_HOST, 465, "ssl", sender, password), None

    security = (env.get("SMTP_SECURITY") or "").strip().lower()
    if security and security not in SECURITIES:
        return None, (f"SMTP_SECURITY must be 'ssl', 'starttls' or 'none', "
                      f"not '{env.get('SMTP_SECURITY')}'.")
    if security == "none" and not login:
        return None, ("SMTP_SECURITY is 'none' without SMTP_LOGIN=none: a password is not "
                      "sent over a connection that is not encrypted.")
    port_text = (env.get("SMTP_PORT") or "").strip()
    if port_text:
        if not port_text.isdigit() or not 0 < int(port_text) < 65536:
            return None, f"SMTP_PORT must be a port number, not '{port_text}'."
        port = int(port_text)
    else:
        port = _DEFAULT_PORTS[security or "starttls"]
    security = security or ("ssl" if port == 465 else "starttls")

    if login:
        clash = [name for name in ("SMTP_USER", "SMTP_PASSWORD", "SMTP_PASSWORD_FILE")
                 if (env.get(name) or "").strip()]
        if clash:
            return None, (f"SMTP_LOGIN is 'none', but {' and '.join(clash)} "
                          f"{'is' if len(clash) == 1 else 'are'} set: remove one or the other.")
        return MailServer(host, port, security, "", ""), None

    user = (env.get("SMTP_USER") or "").strip() or sender
    if problem := unreadable_file(env, "SMTP_PASSWORD"):
        return None, problem
    password = read_secret(env, "SMTP_PASSWORD")
    if not password:
        return None, ("SMTP_HOST is set without SMTP_PASSWORD or SMTP_PASSWORD_FILE. For a "
                      "server that needs no login, set SMTP_LOGIN=none.")
    return MailServer(host, port, security, user, password), None


def mail_server(env: Mapping[str, str], sender: str) -> MailServer:
    """The mail server the settings in *env* describe (``find_mail_server``).

    Raises:
        MailSettingsError: A setting is missing or not valid; the message says which.
    """
    server, problem = find_mail_server(env, sender)
    if problem:
        raise MailSettingsError(problem)
    return server
