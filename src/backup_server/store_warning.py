"""The email and the notification that a store, local or remote, is filling up, or has room
again.

``web.store`` decides when; this composes them.
"""

from email.mime.multipart import MIMEMultipart

from .database import LOCAL
from .email_message import make_message
from .language import _, ngettext, size
from .notify import Notification


def subject(which: str, store: dict | None) -> str:
    """The subject line: when the store will be full, or that it has room."""
    if store is None:
        return _("Local backup store has room again") if which == LOCAL \
            else _("Remote backup store has room again")
    if which == LOCAL:
        return ngettext("Local backup store almost full: full in about %(num)s day",
                        "Local backup store almost full: full in about %(num)s days",
                        store["days_left"])
    return ngettext("Remote backup store almost full: full in about %(num)s day",
                    "Remote backup store almost full: full in about %(num)s days",
                    store["days_left"])


def notice(which: str, store: dict | None) -> Notification:
    """The notification, about the same as ``compose``."""
    lines = () if store is None else (
        _("%(free)s free of %(size)s, and about %(pace)s more a day.", free=size(store["free"]),
          size=size(store["size"]), pace=size(round(store["pace"]))),)
    return Notification("store", subject(which, store), lines, problem=store is not None)


def compose(which: str, store: dict | None, sender: str,
            recipients: list[str]) -> MIMEMultipart:
    """The email, in HTML and plain text.

    Args:
        which: The store, ``local`` or ``remote``.
        store: The store as ``web.store.store()`` gives it, when it fills up;
            None when it has room again.
        recipients: The To address, then the copy for the admin, if any.
    """
    if store is not None:
        store = {**store, **{f"{part}_text": size(round(store[part]))
                             for part in ("size", "free", "backups", "other", "pace")}}
    return make_message("store", subject(which, store), sender, recipients,
                        which=which, store=store)
