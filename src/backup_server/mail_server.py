"""The mail server that reports go through.

The server is set in the environment, never in ``backup_config.yml``, as its
password must not be in the configuration file:

- ``SMTP_HOST``: the server. Without it reports go through Gmail, with the
  ``email_sender`` address as the login and ``GMAIL_PASSWORD`` (or the file
  ``GMAIL_PASSWORD_FILE`` names) as its app password, as before 0.7.0.
- ``SMTP_SECURITY``: ``ssl`` (a TLS connection from the start, usually port
  465) or ``starttls`` (a plain connection that is upgraded, usually port 587).
- ``SMTP_PORT``: the port; by default 465 for ``ssl`` and 587 for
  ``starttls``. Without ``SMTP_SECURITY``, port 465 means ``ssl`` and any
  other port ``starttls``.
- ``SMTP_USER``: the login; by default the ``email_sender`` address.
- ``SMTP_PASSWORD``, or ``SMTP_PASSWORD_FILE`` for a file that holds it.
"""

import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

# The environment variables of the mail server, which the web app copies from
# its own configuration (see ``config.BaseConfig``).
MAIL_SETTINGS = (
    "SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "SMTP_USER", "SMTP_PASSWORD",
    "SMTP_PASSWORD_FILE", "GMAIL_PASSWORD", "GMAIL_PASSWORD_FILE",
)

SECURITIES = ("ssl", "starttls")
_DEFAULT_PORTS = {"ssl": 465, "starttls": 587}
_GMAIL_HOST = "smtp.gmail.com"
_TIMEOUT_SECONDS = 30


class MailSettingsError(ValueError):
    """The mail server's settings are missing or not valid."""


@dataclass(frozen=True)
class MailServer:
    """An SMTP server, and the login to send through it."""

    host: str
    port: int
    security: str
    user: str
    password: str = field(repr=False)

    @property
    def label(self) -> str:
        """The server as a person reads it, such as ``smtp.gmail.com:465 (SSL)``."""
        return f"{self.host}:{self.port} ({self.security.upper()})"

    def connect(self, timeout: float = _TIMEOUT_SECONDS) -> smtplib.SMTP:
        """An encrypted connection to the server, not logged in yet.

        Raises:
            OSError, smtplib.SMTPException: The server cannot be reached, or
                does not offer the encryption that is set.
        """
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

    def send(self, sender: str, recipients: list[str], message: str) -> None:
        """Send a message to each of *recipients*.

        The server delivers to these addresses, whatever the headers of the
        message say: a copy (CC) is only sent when its address is one of them.

        Raises:
            OSError, smtplib.SMTPException: The message was not sent.
        """
        with self.connect() as smtp:
            smtp.login(self.user, self.password)
            smtp.sendmail(from_addr=sender, to_addrs=recipients, msg=message)


def _secret(env: Mapping[str, str], name: str) -> str:
    """The value of *name*, or else the content of the file *name*_FILE names."""
    if value := env.get(name) or "":
        return value
    if path := (env.get(f"{name}_FILE") or "").strip():
        try:
            return Path(path).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise MailSettingsError(f"Cannot read {name}_FILE ({path}): {exc.strerror}") from exc
    return ""


def mail_server(env: Mapping[str, str], sender: str) -> MailServer:
    """The mail server the settings in *env* describe.

    Args:
        env: The environment, or the web app's copy of the settings in it.
        sender: The ``email_sender`` address of the configuration: the login
            for Gmail, and for another server when ``SMTP_USER`` is not set.

    Raises:
        MailSettingsError: A setting is missing or not valid; the message says which.
    """
    host = (env.get("SMTP_HOST") or "").strip()
    if not host:
        password = _secret(env, "GMAIL_PASSWORD")
        if not password:
            raise MailSettingsError(
                "No mail server is set: set SMTP_HOST and SMTP_PASSWORD, "
                "or GMAIL_PASSWORD to send through Gmail."
            )
        return MailServer(_GMAIL_HOST, 465, "ssl", sender, password)

    security = (env.get("SMTP_SECURITY") or "").strip().lower()
    if security and security not in SECURITIES:
        raise MailSettingsError(
            f"SMTP_SECURITY must be 'ssl' or 'starttls', not '{env.get('SMTP_SECURITY')}'."
        )
    port_text = (env.get("SMTP_PORT") or "").strip()
    if port_text:
        if not port_text.isdigit() or not 0 < int(port_text) < 65536:
            raise MailSettingsError(f"SMTP_PORT must be a port number, not '{port_text}'.")
        port = int(port_text)
    else:
        port = _DEFAULT_PORTS[security or "starttls"]
    security = security or ("ssl" if port == 465 else "starttls")

    user = (env.get("SMTP_USER") or "").strip() or sender
    password = _secret(env, "SMTP_PASSWORD")
    if not password:
        raise MailSettingsError("SMTP_HOST is set without SMTP_PASSWORD or SMTP_PASSWORD_FILE.")
    return MailServer(host, port, security, user, password)
