"""Protection against cross-site request forgery.

Every request that can change something (any method but GET, HEAD and OPTIONS)
must carry the token of the session: a form in its ``csrf_token`` field, a
script in the ``X-CSRF-Token`` header. Another site cannot read the token, so
it cannot make the browser of a logged-in administrator post one. The
SameSite=Lax session cookie already keeps most such posts out; the token also
covers what Lax does not, such as a post from another site on the same domain.

Templates put the token in a form with ``{{ csrf_field() }}``; ``base.html``
puts it in a meta tag, and adds it to every same-origin ``fetch`` that is not
a GET. The token belongs to the session: logging in clears the session, and
with it the token, so a token seen before the login is no use after it.
"""

import hmac
import secrets

from flask import current_app, jsonify, render_template, request, session
from markupsafe import Markup, escape

from web.i18n import _

FIELD = "csrf_token"
HEADER = "X-CSRF-Token"
_SESSION_KEY = "_csrf_token"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def csrf_token() -> str:
    """The token of the current session, made on first use."""
    token = session.get(_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[_SESSION_KEY] = token
    return token


def csrf_field() -> Markup:
    """A hidden form field with the session's token."""
    return Markup(f'<input type="hidden" name="{FIELD}" value="{escape(csrf_token())}">')


def _refuse():
    """The answer to a request without the right token: JSON for a script,
    a page for a form."""
    message = _("The page was open too long or came from elsewhere. Reload it and try again.")
    if request.is_json or request.headers.get(HEADER) is not None:
        return jsonify({"success": False, "error": message}), 400
    return render_template("web/csrf_error.html", message=message), 400


def check_csrf():
    """Refuses a request that can change something without the session's token."""
    if request.method in _SAFE_METHODS or not current_app.config.get("CSRF_ENABLED", True):
        return None
    expected = session.get(_SESSION_KEY)
    sent = request.headers.get(HEADER) or request.form.get(FIELD, "")
    if not expected or not sent or not hmac.compare_digest(sent, expected):
        current_app.logger.warning(
            "Refused a %s to %s without a valid CSRF token", request.method, request.path
        )
        return _refuse()
    return None


def init_csrf(app) -> None:
    """Checks every request, and gives templates ``csrf_token()`` and ``csrf_field()``."""
    app.before_request(check_csrf)
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["csrf_field"] = csrf_field
