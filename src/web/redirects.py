"""Where to send the user after a form post or a login, without open redirects.

Nothing a client sends is used as a redirect URL as such:

- Forms that return to another page (the setup wizard reuses the forms of the
  operational pages, and the Schedule page opens the task form) send
  ``?next=<endpoint>``; only endpoints listed in ``_NEXT_ENDPOINTS`` are
  accepted, and the URL is built with ``url_for``.
- The page someone asked for before logging in is kept on the server under a
  random token, which the login URL carries; only paths on this site are kept.
"""

import secrets
import threading
import time
from collections import OrderedDict

from flask import request, url_for

# Pages a form may return to with ?next=. Values are fixed strings, so the
# chosen endpoint never comes from the request itself.
_NEXT_ENDPOINTS = {
    "setup.step_config": "setup.step_config",
    "setup.step_ssh_keys": "setup.step_ssh_keys",
    "setup.step_connections": "setup.step_connections",
    "setup.step_schedule": "setup.step_schedule",
    "schedule.index": "schedule.index",
}


def next_endpoint(default: str) -> str:
    """The endpoint ``?next=`` names, or *default* when it is absent or not one of the allowed
    pages."""
    return _NEXT_ENDPOINTS.get(request.args.get("next", ""), default)


def next_url(default_endpoint: str) -> str:
    """Return the URL of the page named by ``?next=``, or of *default_endpoint*.

    Args:
        default_endpoint: The endpoint to use when ``next`` is absent or not
            one of the allowed pages.

    Returns:
        A URL on this site, built with ``url_for``.
    """
    return url_for(next_endpoint(default_endpoint))


def local_path(path: str | None) -> str | None:
    """Return *path* when it is a path on this site, else None.

    A path must start with a single ``/``. ``//host`` and ``/\\host`` are read
    by browsers as another site, and anything with a scheme or a backslash is
    refused.

    Args:
        path: A candidate path, such as the page requested before logging in.

    Returns:
        The path, or None when it could lead off this site.
    """
    if not path or not path.startswith("/") or path.startswith("//"):
        return None
    route = path.split("?", 1)[0]
    if "\\" in route or ":" in route.split("/", 2)[1]:
        return None
    return path


# Pages requested before logging in, by token: {token: (time stored, path)}.
# Kept on the server rather than in the session cookie, so a request made
# without being logged in does not set a cookie (which, arriving late, could
# replace the cookie of a login made meanwhile in another tab), each login
# attempt keeps its own page, and a long path cannot outgrow the cookie.
# Gunicorn runs one worker process, so memory is shared by all requests; after
# a restart a pending login simply goes to the home page.
_LOGIN_TARGETS: OrderedDict[str, tuple[float, str]] = OrderedDict()
_LOGIN_TARGETS_LOCK = threading.Lock()
_LOGIN_TARGETS_MAX = 256
_LOGIN_TARGET_TTL = 3600  # seconds
_LOGIN_TARGET_MAX_LEN = 2048


def remember_login_target() -> str | None:
    """Keep the current request's page to return to after logging in.

    Returns:
        A token for the login URL, or None when the page is not worth keeping
        (not a GET, not a local path, or longer than the limit).
    """
    if request.method != "GET":
        return None
    query = request.query_string.decode("utf-8", "replace")
    path = local_path(request.path + (f"?{query}" if query else ""))
    if path is None or len(path) > _LOGIN_TARGET_MAX_LEN:
        return None
    token = secrets.token_urlsafe(16)
    now = time.monotonic()
    with _LOGIN_TARGETS_LOCK:
        _LOGIN_TARGETS[token] = (now, path)
        while len(_LOGIN_TARGETS) > _LOGIN_TARGETS_MAX:
            _LOGIN_TARGETS.popitem(last=False)
    return token


def pop_login_target(token: str | None) -> str | None:
    """Return and forget the page kept under *token*, if still valid.

    Args:
        token: The token from the login URL, if any.

    Returns:
        The local path to return to, or None.
    """
    if not token:
        return None
    with _LOGIN_TARGETS_LOCK:
        entry = _LOGIN_TARGETS.pop(token, None)
    if entry is None or time.monotonic() - entry[0] > _LOGIN_TARGET_TTL:
        return None
    return entry[1]
