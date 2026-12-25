"""The General page: the settings of backup_config.yml that concern every task.

GET  /general/        — the form
POST /general/save    — write the settings that changed
POST /general/check   — the form checked as it is typed, as JSON

As the task form, it writes the file through the checks and the save of the
configuration editor (``config_editor._validate`` and ``_write``).
``web.settings_form`` writes the settings into the file and leaves the rest of
it as it was. The stores are shown, and changed in the editor.

The page also opens when setup was finished once and the file cannot be used
any more, as it says what is wrong with it.
"""

import functools
import logging

import yaml
from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from backup_server.config_file import DEFAULT_STORE_WARNING_DAYS
from web import settings_form
from web.auth import login_required
from web.i18n import _
from web.mail import server_label
from web.routes.config_editor import _config_path, _syntax_error, _validate, _write
from web.routes.connections import notifications
from web.setup_state import is_setup_complete, was_finished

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


def _read() -> tuple[str, dict, dict | None]:
    """The configuration's text, its settings, and what is wrong when it has
    none: ``text``, and ``line`` when it is not valid YAML."""
    path = _config_path()
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    try:
        config = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        return text, {}, {"text": _syntax_error(exc), "line": mark.line + 1 if mark else None}
    if config is not None and not isinstance(config, dict):
        return text, {}, {"text": _validate(text)[0], "line": None}
    return text, config or {}, None


def _render(values: dict | None, errors: list[str], status: int = 200):
    app = current_app._get_current_object()
    _text, config, problem = _read()
    return render_template(
        "web/general.html",
        values=values or settings_form.form_values(config),
        errors=errors,
        problem=problem,
        stores=[config.get("dir_backup_local"), config.get("dir_backup_remote")],
        default_days=DEFAULT_STORE_WARNING_DAYS,
        mail_server=server_label(app),
        **notifications(app),
    ), status


def _written(form) -> tuple[str | None, list[str]]:
    """The configuration with the posted settings in it, and the errors of
    the editor's checks; no text when it cannot be written at all."""
    text, config, problem = _read()
    if problem:
        return None, [problem["text"]]
    values = settings_form.settings_values(form, config)
    if form.get("email") and not (values["email_sender"] or values["email_report"]):
        return None, [_("Fill in who the emails are from and who gets the reports, or switch "
                        "email off.")]
    try:
        written = settings_form.apply(text, values)
    except ValueError as exc:
        logger.warning("Cannot write the general settings into the configuration: %s", exc)
        return None, [_("The settings cannot be written into the configuration as it is. "
                        "Change them in the configuration editor.")]
    return written, _validate(written)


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
    """Write the settings, checked as a save in the editor is."""
    written, errors = _written(request.form)
    if written is None or errors:
        values = {key: request.form.get(key, "") for key in settings_form.form_values(None)}
        return _render(values, errors, 422)
    return _write(written, "settings_form", _("General settings saved."), done="general.index")


@bp.route("/check", methods=["POST"])
@login_required
@_finished_once
def check():
    """The form as typed, checked: ``errors`` as a save would give them."""
    return jsonify({"errors": _written(request.form)[1], "notes": [], "next_runs": []})
