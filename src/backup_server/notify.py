"""Push notifications: a short message through ntfy, Gotify or a webhook when
something needs a look, next to the emails or instead of them.

They are set in the environment, never in ``backup_config.yml``: an ntfy topic
on a public server is as good as a password.

- ``NOTIFY_SERVICE``: ``ntfy``, ``gotify`` or ``webhook``. Without it there
  are no notifications.
- ``NOTIFY_URL``, or ``NOTIFY_URL_FILE`` for a file that holds it: for ntfy
  the server with the topic (``https://ntfy.example.org/backups``), for Gotify
  the server, for a webhook the address that gets the message.
- ``NOTIFY_TOKEN``, or ``NOTIFY_TOKEN_FILE``: Gotify's application token,
  which it needs; for ntfy and a webhook an access token, sent as
  ``Authorization: Bearer``, when the server asks for one.
- ``WEB_URL``: the address of the web UI, for the link in the message.

A notification that cannot be sent is logged and never stops what it reports
on. What is logged and shown never holds the address or the token: only the
service and its host.

A notification is in the language in use where it is made (``backup_server.language``): what
sends one makes it within ``speaking(of_config(config))``. The log stays English, so it names a
notification by its ``event``.
"""

import http.client
import json
import logging
import re
import socket
import ssl
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

from .language import N_, _, language, speaking
from .mail_server import read_secret, unreadable_file

logger = logging.getLogger(__name__)

# The environment variables, which the web app copies from its own
# configuration (see ``config.BaseConfig``).
NOTIFY_SETTINGS = (
    "NOTIFY_SERVICE", "NOTIFY_URL", "NOTIFY_URL_FILE", "NOTIFY_TOKEN", "NOTIFY_TOKEN_FILE",
    "WEB_URL",
)

SERVICES = {"ntfy": "ntfy", "gotify": "Gotify", "webhook": "webhook"}
_TIMEOUT_SECONDS = 10
# ntfy turns a message over 4096 bytes into an attachment
_MAX_LINES = 10
_MAX_LINE = 250
# An address or token holds no spaces, line ends or characters outside ASCII
_PRINTABLE_RE = re.compile(r"[!-~]+")

EMAIL_FAILED = N_("The email about this could not be sent; the log says why.")

# The emails that are no problem themselves when they cannot be sent: the title of the
# notification about it, and its lines
_EMAILS_FAILED = {
    "report": (N_("Email not sent: back-up report"),
               N_("The back-up report could not be emailed; the log says why."),
               N_("Nothing failed in the backup itself.")),
    "summary": (N_("Email not sent: weekly summary"),
                N_("The weekly summary could not be emailed; the log says why."),
                N_("Mnemosynce tries again every hour.")),
}


@dataclass(frozen=True)
class Notification:
    """A short message.

    ``event`` says what it is about, for a webhook: ``run_failed``,
    ``configuration``, ``backups_stopped``, ``store``, ``check``, ``trial``,
    ``email_failed`` or ``test``.
    ``problem`` is False for one that says a problem is over.
    ``language`` is the one it is made in, for what is added to it later.
    """

    event: str
    title: str
    lines: tuple[str, ...] = ()
    problem: bool = True
    language: str = field(default_factory=language, repr=False)

    @property
    def message(self) -> str:
        """The lines as one text, cut to what every service takes."""
        lines = [line if len(line) <= _MAX_LINE else line[:_MAX_LINE - 1] + "…"
                 for line in self.lines[:_MAX_LINES]]
        if (more := len(self.lines) - _MAX_LINES) > 0:
            with speaking(self.language):
                lines.append(_("… and %(count)s more", count=more))
        return "\n".join(lines) or self.title

    def without_email(self) -> "Notification":
        """The same notification, saying that the email about it was not sent:
        first, so it is never cut off."""
        with speaking(self.language):
            return Notification(self.event, self.title, (_(EMAIL_FAILED), *self.lines))


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse a redirect: following one would turn the message into a plain
    page request, which succeeds without delivering anything."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirects)


@dataclass(frozen=True)
class Notifier:
    """A service that takes notifications, and how to reach it."""

    service: str
    url: str = field(repr=False)
    token: str = field(repr=False)
    web_url: str = ""

    @property
    def label(self) -> str:
        """The service as a person reads it, such as ``ntfy (ntfy.example.org)``."""
        parts = urlsplit(self.url)
        port = f":{parts.port}" if parts.port else ""
        return f"{SERVICES[self.service]} ({parts.hostname}{port})"

    def _request(self, note: Notification) -> urllib.request.Request:
        """The request that delivers *note*, as the service wants it."""
        headers = {"Content-Type": "application/json", "User-Agent": "Mnemosynce"}
        url = self.url
        if self.service == "gotify":
            url = f"{url.rstrip('/')}/message"
            headers["X-Gotify-Key"] = self.token
            body = {"title": note.title, "message": note.message,
                    "priority": 8 if note.problem else 4}
            if self.web_url:
                body["extras"] = {"client::notification": {"click": {"url": self.web_url}}}
        else:
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"
            if self.service == "ntfy":
                # As JSON, to the server itself: a header cannot hold every
                # character a task's name can
                url, topic = url.rstrip("/").rsplit("/", 1)
                url += "/"
                body = {"topic": unquote(topic), "title": note.title, "message": note.message,
                        "priority": 4 if note.problem else 3,
                        "tags": ["warning" if note.problem else "white_check_mark"]}
                if self.web_url:
                    body["click"] = self.web_url
            else:
                body = {"app": "mnemosynce", "event": note.event, "problem": note.problem,
                        "title": note.title, "message": note.message, "url": self.web_url}
        return urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")

    def send(self, note: Notification) -> str | None:
        """Send *note*.

        Returns:
            None when the service took it, otherwise what went wrong, in words
            of our own that name no address or token.
        """
        try:
            with _opener.open(self._request(note), timeout=_TIMEOUT_SECONDS):
                return None
        except urllib.error.HTTPError as exc:
            exc.close()
            return self._refused(exc.code)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            reason = getattr(exc, "reason", exc)
            logger.debug("No notification sent: %s", type(reason).__name__)
            return _no_connection(reason)

    def _refused(self, code: int) -> str:
        """What an answer other than success means."""
        if 300 <= code < 400:
            return (f"The server sends on to another address ({code}): set NOTIFY_URL to that "
                    "address, such as the one with https.")
        if code in (401, 403):
            return f"The server refused the login ({code}): check NOTIFY_TOKEN."
        if code == 404:
            return "The server does not know the address (404): check NOTIFY_URL."
        return f"The server did not take the notification: it answered {code}."


def _no_connection(reason: object) -> str:
    """Why the server could not be reached."""
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "The certificate of the server is not trusted."
    if isinstance(reason, ssl.SSLError):
        return "No encrypted connection: check whether NOTIFY_URL starts with http or https."
    if isinstance(reason, TimeoutError):
        return f"The server did not answer within {_TIMEOUT_SECONDS} seconds."
    if isinstance(reason, socket.gaierror):
        return "The name of the server was not found: check NOTIFY_URL."
    if isinstance(reason, ConnectionRefusedError):
        return "The server refused the connection: check the port in NOTIFY_URL."
    return "No connection to the server: check NOTIFY_URL, and that this server can reach it."


def _address_problem(name: str, url: str) -> str | None:
    """What is wrong with the address in the setting *name*, without repeating it."""
    if not _PRINTABLE_RE.fullmatch(url):
        return f"{name} holds a space or a character an address cannot have."
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        return f"{name} is not a valid address."
    if parts.scheme not in ("http", "https") or not host:
        return f"{name} must be an address that starts with http:// or https://."
    if "@" in parts.netloc:
        return f"{name} must not hold a login."
    return None


def find_notifier(env: Mapping[str, str]) -> tuple[Notifier | None, str | None]:
    """The service the settings in *env* describe.

    Returns:
        ``(notifier, None)``; ``(None, None)`` when notifications are off; or
        ``(None, problem)`` when a setting is missing or not valid. The
        problem names the setting, never an address or token.
    """
    service = (env.get("NOTIFY_SERVICE") or "").strip().lower()
    if not service:
        clash = [name for name in NOTIFY_SETTINGS
                 if name.startswith("NOTIFY_") and (env.get(name) or "").strip()]
        if clash:
            return None, (f"{clash[0]} is set without NOTIFY_SERVICE: set it to "
                          "ntfy, gotify or webhook.")
        return None, None
    if service not in SERVICES:
        return None, "NOTIFY_SERVICE must be 'ntfy', 'gotify' or 'webhook'."

    if problem := unreadable_file(env, "NOTIFY_URL"):
        return None, problem
    url = read_secret(env, "NOTIFY_URL")
    url = url.strip()
    if not url:
        return None, "NOTIFY_SERVICE is set without NOTIFY_URL or NOTIFY_URL_FILE."
    if problem := _address_problem("NOTIFY_URL", url):
        return None, problem
    parts = urlsplit(url)
    if service != "webhook" and (parts.query or parts.fragment):
        return None, "NOTIFY_URL must be an address without ? or #."
    path = parts.path.strip("/")
    if service == "ntfy" and (not path or "/" in path):
        return None, ("NOTIFY_URL needs the topic of ntfy after the server, "
                      "as in https://ntfy.example.org/topic.")

    if problem := unreadable_file(env, "NOTIFY_TOKEN"):
        return None, problem
    token = read_secret(env, "NOTIFY_TOKEN")
    token = token.strip()
    if service == "gotify" and not token:
        return None, ("Gotify needs the token of an application: set NOTIFY_TOKEN "
                      "or NOTIFY_TOKEN_FILE.")
    if token and not _PRINTABLE_RE.fullmatch(token):
        return None, "NOTIFY_TOKEN holds a space or a character a token cannot have."

    web_url = (env.get("WEB_URL") or "").strip()
    if web_url and (problem := _address_problem("WEB_URL", web_url)):
        return None, problem
    return Notifier(service, url, token, web_url), None


def notify(env: Mapping[str, str], note: Notification) -> bool:
    """Send *note* when notifications are set, and log the outcome instead of
    raising: it must not undo what it reports on.

    Returns:
        bool: True when it was sent.
    """
    notifier, problem = find_notifier(env)
    if problem:
        logger.error("Could not send the notification '%s': %s", note.event, problem)
        return False
    if notifier is None:
        return False
    if problem := notifier.send(note):
        logger.error("Could not send the notification '%s' through %s: %s",
                     note.event, notifier.label, problem)
        return False
    logger.info("Sent the notification '%s' through %s", note.event, notifier.label)
    return True


def email_failed(which: str) -> Notification:
    """The notification that an email could not be sent, when what it was
    about is no problem itself: the ``report`` of a run, or the ``summary`` of the week."""
    title, *lines = _EMAILS_FAILED[which]
    return Notification("email_failed", _(title), tuple(_(line) for line in lines))


def trial_message() -> Notification:
    """The notification a person sends to see whether they arrive."""
    return Notification("test", _("Mnemosynce: test notification"),
                        (_("Notifications work. You get one when something needs a look."),),
                        problem=False)
