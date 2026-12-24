"""Authentication: login, logout, and the login-required decorator.

In development (APP_ENV=development) the login check is bypassed entirely —
all routes are accessible without a session. This lets you iterate quickly
without logging in on every restart.

In production every protected route redirects to /login if no valid session
exists.
"""

import functools
import hmac
import logging

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from web.csrf import csrf_token
from web.i18n import _, ngettext
from web.login_limit import limiter
from web.redirects import pop_login_target, remember_login_target

bp = Blueprint("auth", __name__)
logger = logging.getLogger(__name__)


def login_required(view):
    """Decorator that enforces authentication in production.

    In development the wrapped view is called directly without any session
    check, so you never need to log in locally.
    """

    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if current_app.config["APP_ENV"] == "development":
            return view(*args, **kwargs)
        if not session.get("logged_in"):
            # The page to return to stays on the server; the login URL only
            # carries a token for it, so a crafted login link cannot choose
            # where a login ends up.
            token = remember_login_target()
            return redirect(url_for("auth.login", r=token) if token else url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Render and process the login form for the admin interface.

    This validates submitted credentials against the configured admin user
    and password, establishes a session on success, and redirects to the
    originally requested page or the main index.

    Returns:
        A rendered login template for GET requests or failed logins, or
        a redirect response on successful authentication.
    """
    if request.method == "POST":
        client = request.remote_addr or "unknown"
        # A client that failed too often is refused before the password is
        # looked at, so guessing on cannot find it either.
        wait = limiter.blocked_for(client)
        if wait:
            minutes = (wait + 59) // 60
            flash(
                ngettext("Too many failed logins. Try again in %(num)s minute.",
                         "Too many failed logins. Try again in %(num)s minutes.", minutes),
                "danger",
            )
            return render_template("web/login.html"), 429
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        # compare_digest takes as long for a near miss as for a wrong guess.
        user_ok = hmac.compare_digest(
            username.encode(), str(current_app.config["ADMIN_USER"]).encode()
        )
        password_ok = hmac.compare_digest(
            password.encode(), str(current_app.config["ADMIN_PASSWORD"]).encode()
        )
        if user_ok and password_ok:
            limiter.succeeded(client)
            next_page = pop_login_target(request.args.get("r")) or url_for("main.index")
            session.clear()
            session["logged_in"] = True
            csrf_token()  # a new token, set with the login, so tabs opened next share it
            return redirect(next_page)
        limiter.failed(client)
        logger.warning("Failed login from %s", client)
        flash(_("Invalid username or password."), "danger")
    return render_template("web/login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    """Log the current user out and redirect them to the login page.

    This clears any session data associated with the user so subsequent
    requests are treated as unauthenticated. A POST with the CSRF token, so
    another site cannot log the administrator out.
    """
    session.clear()
    return redirect(url_for("auth.login"))
