"""The General page: the settings of backup_config.yml that concern every task.

GET  /general/        — the form
POST /general/save    — write the settings that changed
POST /general/check   — the form checked as it is typed, as JSON

As the task form, it writes the file through the checks and the save of the
configuration editor (``web.config_save``).
``web.settings_form`` writes the settings into the file and leaves the rest of
it as it was. Another store and keeping less have consequences for the snapshots: the page says
them, and asks before it writes that.

The page also opens when setup was finished once and the file cannot be used
any more, as it says what is wrong with it.
"""

import functools
import logging

from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from backup_server.config_file import DEFAULT_STORE_WARNING_DAYS, WEEKDAYS
from backup_server.retention import Policy
from web import more_settings, settings_form
from web.auth import login_required
from web.config_file import read_file
from web.config_forms import removal_notes, settings_notes, to_confirm, written_settings
from web.config_save import save_config
from web.i18n import _
from web.mail import server_label
from web.routes.connections import notifications
from web.setup_state import is_setup_complete, remote_locations, was_finished

logger = logging.getLogger(__name__)
bp = Blueprint("general", __name__, url_prefix="/general")


def _finished_once(view):
    """Redirect to the setup wizard while setup was never finished."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        app = current_app._get_current_object()
        if not (is_setup_complete(app) or was_finished(app)):
            return redirect(url_for("setup.index"))
        return view(*args, **kwargs)
    return wrapped


def _render(values: dict | None, errors: list[str], status: int = 200,
            confirm: dict | None = None):
    app = current_app._get_current_object()
    file = read_file(app)
    shown = values or settings_form.form_values(file.settings)
    return render_template(
        "web/general.html",
        values=shown,
        more_text=more_settings.of_settings(shown),
        more_open=_more_is_wrong(shown, errors) or bool(confirm and confirm["removed"]),
        errors=errors,
        confirm=confirm,
        problem={"text": file.problem, "line": file.line} if file.error else None,
        logins=[location["target"] for location in remote_locations(file.settings)],
        default_days=DEFAULT_STORE_WARNING_DAYS,
        weekdays=WEEKDAYS,
        counts=Policy(),
        mail_server=server_label(app),
        **notifications(app),
    ), status


def _more_is_wrong(form, errors: list[str]) -> bool:
    return more_settings.is_wrong(more_settings.GENERAL_FIELDS, form, errors, written_settings)


@bp.route("/")
@login_required
@_finished_once
def index():
    """The form, with the settings as they are."""
    return _render(None, [])


@bp.route("/save", methods=["POST"])
@login_required
@_finished_once
def save():
    """Write the settings, checked as a save in the editor is. Another store,
    and numbers that keep less, are written only after that was confirmed."""
    written, errors = written_settings(request.form)
    values = {key: request.form.get(key, "") for key in settings_form.form_values(None)}
    if written is None or errors:
        return _render(values, errors, 422)
    if confirm := to_confirm(written, stores=True):
        return _render(values, [], 422, {**confirm, "notes": settings_notes(written)})
    return save_config(written, "settings_form", _("General settings saved."), done="general.index")


@bp.route("/check", methods=["POST"])
@login_required
@_finished_once
def check():
    """The form as typed, checked: ``errors`` as a save would give them,
    ``notes``, and ``more``: what the folded part says, and whether an error is in it."""
    written, errors = written_settings(request.form)
    return jsonify({"errors": errors, "next_runs": [],
                    "more": {"text": more_settings.of_settings(request.form),
                             "wrong": _more_is_wrong(request.form, errors)},
                    "notes": settings_notes(written) + removal_notes(written)
                    if written and not errors else []})
