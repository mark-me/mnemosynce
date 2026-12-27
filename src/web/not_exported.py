"""What an export of the settings does not hold, so a person sets it on the new server: the
environment variables that Mnemosynce is started with, and the mounts.

This is the one list of them. The page after an import shows the texts, and the page about the
copy on the remote store the names of those that this server has. A variable that is new in the
table of the user guide (``user/docker.md``) is added here; ``tests/test_not_exported.py`` fails
until it is.
"""

import os

from backup_server.mail_server import MAIL_SETTINGS
from backup_server.notify import NOTIFY_SETTINGS
from web.i18n import N_, _

# The variables that belong together, with what the page after an import says of them
_ENVIRONMENT = (
    (("SECRET_KEY",), N_("SECRET_KEY, which signs the logins")),
    (("ADMIN_USER", "ADMIN_PASSWORD"),
     N_("ADMIN_USER and ADMIN_PASSWORD, the login of the web UI")),
    (("TZ",), N_("TZ, the time zone the schedules run in")),
    (("TRUSTED_PROXIES",), N_("TRUSTED_PROXIES, when there is a reverse proxy in front")),
    (("DOCS_URL",), N_("DOCS_URL, when the help links go to another copy of the documentation")),
    # GMAIL_ADDRESS is only for the email test while there is no configuration
    ((*MAIL_SETTINGS, "GMAIL_ADDRESS"),
     N_("The mail server: SMTP_HOST with SMTP_USER and SMTP_PASSWORD or "
        "SMTP_PASSWORD_FILE, or with SMTP_LOGIN; or GMAIL_PASSWORD")),
    (NOTIFY_SETTINGS,
     N_("The notifications: NOTIFY_SERVICE with NOTIFY_URL and NOTIFY_TOKEN, or their _FILE "
        "variants, and WEB_URL")),
)
_MOUNTS = N_("The mounts of the stores and of the local sources, at the paths the configuration "
             "names")

#: Every environment variable that no export holds
VARIABLES = tuple(name for names, _text in _ENVIRONMENT for name in names)


def to_set() -> list[str]:
    """What to set on the new server, in the language of the page."""
    return [_(text) for _names, text in _ENVIRONMENT] + [_(_MOUNTS)]


def set_here() -> list[str]:
    """The names of the variables that this server has. Never what is in them: it can be a
    password."""
    return [name for name in VARIABLES if os.environ.get(name)]
