"""The copy of the settings on the remote store, on the page to move to another server.

POST /transfer/copy/password — choose the recovery password, the first or another one
POST /transfer/copy/now      — make a copy
POST /transfer/copy/try      — tell whether a password opens the copy
POST /transfer/copy/without  — want no copy, so the dashboard does not ask for one

``web.settings_copy`` sends it and says what there is. No answer holds a password.
"""

import logging

from flask import Blueprint, current_app, flash, redirect, request, url_for
from markupsafe import escape

from backup_server import settings_copy as engine
from backup_server.export_file import ExportError
from web import settings_copy
from web.auth import login_required
from web.i18n import _
from web.messages import stored
from web.setup_guard import setup_complete_required

logger = logging.getLogger(__name__)
bp = Blueprint("settings_copy", __name__, url_prefix="/transfer/copy")

# How many seconds a page waits for a copy before it says that it is still going
WAIT = 15


def _data():
    return settings_copy.server(current_app).data


def _back():
    return redirect(url_for("transfer.index", _anchor="copy"))


def _send() -> None:
    """Make a copy, and say how it went, or that it is still going."""
    settings_copy.sender.ask(current_app._get_current_object())
    if not settings_copy.sender.wait(WAIT):
        flash(_("The copy is still being sent. Open this page again in a moment to see whether it "
                "arrived."), "info")
        return
    kept = engine.load(_data())
    if kept is None or kept.error or kept.made is None:
        # The page itself says why
        flash(_("There is no new copy."), "danger")
    else:
        flash(_("The copy is on the remote store."), "success")


@bp.route("/password", methods=["POST"])
@login_required
@setup_complete_required
def password():
    """Choose a recovery password, typed twice, and make a copy with it at once."""
    chosen = request.form.get("password", "")
    if chosen != request.form.get("password_again", ""):
        flash(_("The two passwords are not the same."), "danger")
        return _back()
    try:
        engine.choose(_data(), chosen, request.form.get("server", ""))
    except ExportError as exc:
        flash(escape(stored(str(exc))), "danger")
        return _back()
    flash(_("The recovery password is chosen. Write it down, and keep it away from this server."),
          "success")
    _send()
    return _back()


@bp.route("/now", methods=["POST"])
@login_required
@setup_complete_required
def now():
    """Make a copy."""
    if engine.load(_data()) is not None:
        _send()
    return _back()


@bp.route("/try", methods=["POST"])
@login_required
@setup_complete_required
def try_password():
    """Tell whether the password typed is the recovery password."""
    kept = engine.load(_data())
    if kept is None:
        return _back()
    if not engine.opens(kept, request.form.get("password", "")):
        flash(_("This is not the recovery password: it does not open the copy."), "danger")
    elif kept.replaces:
        flash(_("This is the recovery password, but the copy on the remote store still opens with "
                "the one before it."), "warning")
    else:
        flash(_("This is the recovery password: it opens the copy."), "success")
    return _back()


@bp.route("/without", methods=["POST"])
@login_required
@setup_complete_required
def without():
    """Want no copy."""
    engine.do_without(_data())
    logger.info("No copy of the settings is wanted")
    flash(_("The dashboard does not ask for a copy of the settings any more. You can still choose "
            "one under Settings, Move to another server."), "info")
    return redirect(url_for("dashboard.index"))
