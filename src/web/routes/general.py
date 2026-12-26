"""The General page: the settings of backup_config.yml that concern every task.

GET  /general/        — the form
POST /general/save    — write the settings that changed
POST /general/check   — the form checked as it is typed, as JSON

As the task form, it writes the file through the checks and the save of the
configuration editor (``config_editor._validate`` and ``_write``).
``web.settings_form`` writes the settings into the file and leaves the rest of
it as it was. Another store has consequences for the snapshots: the page says
them, and asks before it writes one.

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
from web.routes.config_editor import (
    _check_local_paths,
    _config_path,
    _syntax_error,
    _validate,
    _write,
)
from web.routes.connections import notifications
from web.routes.tasks import untrusted_host_notes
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


def _render(values: dict | None, errors: list[str], status: int = 200,
            confirm: dict | None = None):
    app = current_app._get_current_object()
    _text, config, problem = _read()
    return render_template(
        "web/general.html",
        values=values or settings_form.form_values(config),
        errors=errors,
        confirm=confirm,
        problem=problem,
        logins=[location["target"] for location in remote_locations(config)],
        default_days=DEFAULT_STORE_WARNING_DAYS,
        mail_server=server_label(app),
        **notifications(app),
    ), status


def no_addresses(form) -> list[str]:
    """What to say when email is on without any address."""
    if not form.get("email") or any((form.get(key) or "").strip()
                                    for key in ("email_sender", "email_report")):
        return []
    return [_("Fill in who the emails are from and who gets the reports, or switch email off.")]


def _written(form, apply=settings_form.apply) -> tuple[str | None, list[str]]:
    """The configuration with the posted settings in it, and the errors of
    the editor's checks; no text when it cannot be written at all. ``apply``
    writes them: ``settings_form.apply_setup`` for the setup wizard."""
    text, config, problem = _read()
    if problem:
        return None, [problem["text"]]
    values = settings_form.settings_values(form, config)
    if errors := no_addresses(form):
        return None, errors
    try:
        written = apply(text, values)
    except ValueError as exc:
        logger.warning("Cannot write the general settings into the configuration: %s", exc)
        return None, [_("The settings cannot be written into the configuration as it is. "
                        "Change them in the configuration editor.")]
    return written, _validate(written)


def _changed_stores(written: str) -> list[str]:
    """What happens to the snapshots, for each store that is another one in
    the configuration as it would be written."""
    before, after = _read()[1], yaml.safe_load(written)
    texts = []
    for key in ("dir_backup_local", "dir_backup_remote"):
        old, new = (str(config.get(key) or "") for config in (before, after))
        if not old or old.rstrip("/") == new.rstrip("/"):
            continue
        texts.append(_(
            "The snapshots stay in %(old)s: they are not moved, and Mnemosynce no longer shows "
            "or cleans them up. The next backup starts from nothing in %(new)s and copies every "
            "file again.", old=old, new=new) if key == "dir_backup_local" else _(
            "The second copies stay in %(old)s: they are not moved, and no longer cleaned up. The "
            "next backup sends every snapshot of the local store to %(new)s, which can take long.",
            old=old, new=new))
    return texts


def _notes(written: str, in_use: bool = True) -> list[dict]:
    """What the form says about the settings as typed besides the errors, as
    the task form does (``tasks._notes``). Not in use yet, the stores have no
    snapshots to say anything about, and the setup wizard has a step of its
    own to test the machines."""
    config = yaml.safe_load(written)
    notes = _changed_stores(written) if in_use else []
    notes += _check_local_paths({**config, "tasks": []})
    hosts = untrusted_host_notes(config.get("dir_backup_remote")) if in_use else []
    return [{"text": text} for text in notes] + hosts


def _to_confirm(written: str) -> dict | None:
    """What to confirm before *written* is saved, when it has another store
    than now and the form does not say it was confirmed: ``confirmed`` holds
    the stores the page said it for."""
    if not _changed_stores(written):
        return None
    config = yaml.safe_load(written)
    stores = f"{config['dir_backup_local']} | {config['dir_backup_remote']}"
    if request.form.get("confirmed") == stores:
        return None
    return {"notes": _notes(written), "stores": stores}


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
    """Write the settings, checked as a save in the editor is. Another store
    is written only after it was confirmed."""
    written, errors = _written(request.form)
    values = {key: request.form.get(key, "") for key in settings_form.form_values(None)}
    if written is None or errors:
        return _render(values, errors, 422)
    if confirm := _to_confirm(written):
        return _render(values, [], 422, confirm)
    return _write(written, "settings_form", _("General settings saved."), done="general.index")


@bp.route("/check", methods=["POST"])
@login_required
@_finished_once
def check():
    """The form as typed, checked: ``errors`` as a save would give them, and
    ``notes``."""
    written, errors = _written(request.form)
    return jsonify({"errors": errors, "next_runs": [],
                    "notes": _notes(written) if written and not errors else []})
