"""Where to send the user after a form post or a login, without open redirects.

Nothing a client sends is used as a redirect URL as such:

- Forms that return to another page (the setup wizard reuses the forms of the
  operational pages) send ``?next=<endpoint>``; only endpoints listed in
  ``_NEXT_ENDPOINTS`` are accepted, and the URL is built with ``url_for``.
- The page someone asked for before logging in is kept in the session and only
  used when it is a path on this site.
"""

from flask import request, url_for

# Pages a form may return to with ?next=. Values are fixed strings, so the
# chosen endpoint never comes from the request itself.
_NEXT_ENDPOINTS = {
    "setup.step_config": "setup.step_config",
    "setup.step_ssh_keys": "setup.step_ssh_keys",
    "setup.step_schedule": "setup.step_schedule",
}


def next_url(default_endpoint: str) -> str:
    """Return the URL of the page named by ``?next=``, or of *default_endpoint*.

    Args:
        default_endpoint: The endpoint to use when ``next`` is absent or not
            one of the allowed pages.

    Returns:
        A URL on this site, built with ``url_for``.
    """
    endpoint = _NEXT_ENDPOINTS.get(request.args.get("next", ""), default_endpoint)
    return url_for(endpoint)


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
    if "\\" in path or ":" in path.split("/", 2)[1]:
        return None
    return path
