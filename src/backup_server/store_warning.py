"""The email that a store, local or remote, is filling up, or has room again.

``web.store`` decides when; this composes it.
"""

from email.mime.multipart import MIMEMultipart

from .email_message import make_message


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
    return make_message("store", subject(which, store), sender, recipients,
                        which=which, store=store)
