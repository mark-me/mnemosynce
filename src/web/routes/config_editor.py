"""YAML configuration editor routes."""

import logging

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from markupsafe import escape

from backup_server.dumps import (
    dump_command,
    dump_errors,
    dump_name,
    each_before,
    is_dump_settings,
)
from web import config_history as history
from web.auth import login_required
from web.clock import show_unix
from web.config_file import (
    parse,
    read_file,
    tasks_of,
)
from web.config_forms import editor_text, to_confirm
from web.config_save import config_errors, save_config, why_not_saved
from web.i18n import _
from web.routes.setup_wizard import refused_config

logger = logging.getLogger(__name__)
bp = Blueprint("config_editor", __name__, url_prefix="/config")


def _config_path():
    """Return the filesystem path to the active backup configuration file.

    This reads the CONFIG_PATH setting from the current Flask application
    so helper functions and routes can load or overwrite the YAML config.

    Returns:
        The Path-like object configured as CONFIG_PATH on the Flask app.
    """
    return current_app.config["CONFIG_PATH"]


def _dump_commands(raw_yaml: str) -> list[dict]:
    """The commands written from the dump settings of the tasks in *raw_yaml*,
    for the editor to show what will run: ``{"task", "command"}`` for each
    database whose settings are valid, with its ``number`` in a list and its
    ``name``. Empty when the YAML does not parse."""
    commands = []
    for task in tasks_of(parse(raw_yaml)[0]):
        if not isinstance(task.get("dir_source"), str):
            continue
        in_list = isinstance(task.get("before_backup"), list)
        for number, one in enumerate(each_before(task), 1):
            if is_dump_settings(one["before_backup"]) and not dump_errors(one):
                commands.append({"task": task.get("name", "?"), "command": dump_command(one),
                                 "number": number if in_list else None,
                                 "name": dump_name(one["before_backup"])})
    return commands


@bp.route("/", methods=["GET"])
@login_required
def editor():
    """The editor with the saved configuration, or an example while there is none."""
    file = read_file(current_app)
    raw = editor_text(file)
    return render_template(
        "web/config_editor.html",
        raw_yaml=raw,
        file_exists=file.exists,
        errors=[] if file.readable else [file.problem],
        dump_commands=_dump_commands(raw),
    )


@bp.route("/", methods=["POST"])
@login_required
def save():
    """Validate and persist posted YAML configuration from the editor form.

    This runs structural checks on the submitted YAML, redisplaying the
    editor with error messages when validation fails, or with the snapshots
    that would go when it keeps less, or writes the new
    configuration to disk and redirects back to the editor on success. The
    editor of the setup wizard posts here too, and is shown again itself.

    Returns:
        A rendered editor template with validation errors and 422 status
        for invalid input, or a redirect response after a successful save.
    """
    raw = request.form.get("raw_yaml", "")
    errors = why_not_saved(raw)
    confirm = None if errors else to_confirm(raw)
    if errors or confirm:
        if request.args.get("next") == "setup.step_config":
            return refused_config(raw, errors, confirm)
        for error in errors:
            flash(escape(error), "danger")
        return render_template(
            "web/config_editor.html",
            raw_yaml=raw,
            file_exists=_config_path().exists(),
            errors=errors,
            confirm=confirm,
            dump_commands=_dump_commands(raw),
        ), 422

    source = "setup" if request.args.get("next", "").startswith("setup.") else "editor"
    return save_config(raw, source)


@bp.route("/reset", methods=["POST"])
@login_required
def reset():
    """Open the editor again with the saved configuration."""
    flash(_("Your changes are discarded: this is the saved version again."), "info")
    return redirect(url_for("config_editor.editor"))


# ----------------------------------------------------------------------------
# The history of the configuration
# ----------------------------------------------------------------------------

@bp.route("/history/")
@login_required
def history_list():
    """Every version of the configuration, newest first, each with its change
    against the version before."""
    config = _config_path()
    if read_file(current_app).readable:
        history.keep_outside_change(config)
    found = history.versions(config)
    texts = {v["id"]: history.read_version(config, v["id"]) or "" for v in found}
    for index, version in enumerate(found):
        before = found[index + 1]["id"] if index + 1 < len(found) else None
        version["shown"] = show_unix(version["time"], seconds=True)
        version["change"] = history.change(texts[before] if before else "", texts[version["id"]])
        version["first"] = before is None
    return render_template("web/config_history.html", versions=found,
                           current=found[0]["id"] if found else None)


def _version_or_404(version_id: str) -> str:
    text = history.read_version(_config_path(), version_id)
    if text is None:
        abort(404)
    return text


@bp.route("/history/<version_id>")
@login_required
def history_version(version_id: str):
    """A version: what putting it back changes in the configuration as it is
    now, whether it still passes the checks, and the snapshots that would go."""
    text = _version_or_404(version_id)
    errors = config_errors(text)
    confirm = None if errors else to_confirm(text)
    return _render_version(version_id, text, errors, confirm and {**confirm, "first": True})


def _render_version(version_id: str, text: str, errors: list[str], confirm: dict | None):
    config = _config_path()
    now = read_file(current_app).text
    version = next(v for v in history.versions(config) if v["id"] == version_id)
    version["shown"] = show_unix(version["time"], seconds=True)
    return render_template("web/config_version.html", version=version, raw_yaml=text,
                           change=history.change(now, text), errors=errors, confirm=confirm)


@bp.route("/history/<version_id>/restore", methods=["POST"])
@login_required
def history_restore(version_id: str):
    """Put a version back: a save like any other, checked first."""
    text = _version_or_404(version_id)
    if errors := why_not_saved(text):
        for error in errors:
            flash(escape(error), "danger")
        return redirect(url_for("config_editor.history_version", version_id=version_id))
    if confirm := to_confirm(text):
        return _render_version(version_id, text, [], confirm), 422
    return save_config(text, "restore", _("The earlier version is put back."),
                       done="config_editor.history_list")


@bp.route("/history/<version_id>/open")
@login_required
def history_open(version_id: str):
    """A version in the editor, to fix one that no longer passes the checks;
    nothing is written until it is saved."""
    text = _version_or_404(version_id)
    return render_template("web/config_editor.html", raw_yaml=text,
                           file_exists=_config_path().exists(), errors=config_errors(text),
                           dump_commands=_dump_commands(text))
