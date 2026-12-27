"""Moving to another server: export this one, import another's export.

GET  /transfer/                 — Export and Import
POST /transfer/export           — the export, encrypted with the password given
POST /transfer/import           — open an export with its password, and hold it
GET  /transfer/import/<token>   — what the held export holds, to confirm
POST /transfer/import/<token>   — put it in place
POST /transfer/import/<token>/cancel — drop it

``backup_server.export_file`` makes and opens an export, and ``web.transfer``
applies it. These routes need a login, not a finished setup: an import is the
first choice of the setup wizard on a new server.
"""

import logging
from datetime import date, datetime
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from markupsafe import escape

from backup_server import export_file
from config.version import app_version
from web import runs, scheduler, settings_copy, transfer
from web.auth import login_required
from web.clock import show
from web.config_file import read_config
from web.config_save import missing_folders
from web.i18n import N_, _
from web.messages import stored
from web.setup_state import is_setup_complete

logger = logging.getLogger(__name__)
bp = Blueprint("transfer", __name__, url_prefix="/transfer")

# The largest export an import takes: the run history of years fits many times
_MAX_UPLOAD = 512 * 1024 * 1024

# What an export cannot hold, named after an import
_NOT_IN_THE_FILE = [
    N_("ADMIN_USER and ADMIN_PASSWORD, the login of the web UI"),
    N_("The mail server: SMTP_HOST with SMTP_USER and SMTP_PASSWORD or "
       "SMTP_PASSWORD_FILE, or with SMTP_LOGIN; or GMAIL_PASSWORD"),
    N_("The notifications: NOTIFY_SERVICE with NOTIFY_URL and NOTIFY_TOKEN, or their _FILE "
       "variants, and WEB_URL"),
    N_("SECRET_KEY, which signs the logins"),
    N_("TZ, the time zone the schedules run in"),
    N_("The mounts of the stores and of the local sources, at the paths the configuration "
       "names"),
]


def _paths() -> tuple[Path, Path, Path, Path]:
    cfg = current_app.config
    return (Path(cfg["DATA_ROOT"]), Path(cfg["CONFIG_PATH"]), Path(cfg["SSH_KEY_DIR"]),
            Path(cfg["DB_PATH"]))


@bp.route("/")
@login_required
def index():
    """Export this server, or import another's export."""
    config = _paths()[1]
    app = current_app._get_current_object()
    complete = is_setup_complete(app)
    return render_template("web/transfer.html", has_config=config.exists(),
                           min_password=export_file.MIN_PASSWORD, setup_complete=complete,
                           copy=settings_copy.shown(app) if complete else None)


@bp.route("/export", methods=["POST"])
@login_required
def export():
    """The export file, encrypted with the password given twice."""
    password = request.form.get("password", "")
    if password != request.form.get("password_again", ""):
        flash(_("The two passwords are not the same."), "danger")
        return redirect(url_for("transfer.index"))
    config, ssh_dir, db = _paths()[1:]
    try:
        key = export_file.make_key(password)
        payload = export_file.collect(config, ssh_dir, db, app_version())
        blob = export_file.encrypt(payload, key)
    except export_file.ExportError as exc:
        flash(escape(stored(str(exc))), "danger")
        return redirect(url_for("transfer.index"))
    name = f"mnemosynce-{date.today().isoformat()}.export"
    logger.info("Export made: %d files", len(payload.files))
    return Response(blob, mimetype="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.route("/import", methods=["POST"])
@login_required
def import_open():
    """Open an export with its password, and hold it for the confirmation."""
    if (request.content_length or 0) > _MAX_UPLOAD:
        flash(_("The file is larger than an export can be."), "danger")
        return redirect(url_for("transfer.index", _anchor="import"))
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        flash(_("Choose the export file."), "danger")
        return redirect(url_for("transfer.index", _anchor="import"))
    root = _paths()[0]
    try:
        archive = export_file.decrypt(upload.read(), request.form.get("password", ""),
                                      app_version())
        export_file.unpack(archive)       # damaged contents are refused here, not later
    except export_file.ExportError as exc:
        flash(escape(stored(str(exc))), "danger")
        return redirect(url_for("transfer.index", _anchor="import"))
    token = transfer.hold(root, archive)
    return redirect(url_for("transfer.import_review", token=token))


def _held_or_404(token: str) -> export_file.Payload:
    root = _paths()[0]
    payload = transfer.held(root, token)
    if payload is None:
        abort(404)
    return payload


def _made(manifest: dict) -> str:
    """When the export was made; as the file says it when that is no time."""
    created = str(manifest.get("created", ""))
    try:
        return show(datetime.fromisoformat(created))
    except ValueError:
        return created


@bp.route("/import/<token>")
@login_required
def import_review(token: str):
    """What the export holds, and what an import replaces, before anything
    is written."""
    payload = _held_or_404(token)
    config = _paths()[1]
    return render_template("web/transfer_review.html", token=token, manifest=payload.manifest,
                           created=_made(payload.manifest),
                           replaces=config.exists(), running=runs.is_run_active())


@bp.route("/import/<token>", methods=["POST"])
@login_required
def import_apply(token: str):
    """Put the held export in place, and say what comes next."""
    payload = _held_or_404(token)
    if runs.is_run_active():
        flash(_("A backup, a restore or a check is running: import when it is done."), "warning")
        return redirect(url_for("transfer.import_review", token=token))
    root, config, ssh_dir, db = _paths()
    transfer.apply(payload, config, ssh_dir, db)
    transfer.release(root, token)
    app = current_app._get_current_object()
    scheduler.refresh_jobs(app)
    settings_copy.after_change(app)
    logger.info("Import done: %s tasks, %s keys", len(payload.manifest.get("tasks", [])),
                len(payload.manifest.get("keys", [])))
    missing = missing_folders(read_config(app))
    return render_template(
        "web/transfer_done.html", manifest=payload.manifest, missing=missing,
        not_in_the_file=[_(item) for item in _NOT_IN_THE_FILE],
        next_url=url_for("machines.index") if is_setup_complete(app)
        else url_for("setup.step_machines"))


@bp.route("/import/<token>/cancel", methods=["POST"])
@login_required
def import_cancel(token: str):
    """Drop the held export; nothing was written."""
    root = _paths()[0]
    transfer.release(root, token)
    flash(_("The import is cancelled; nothing was changed."), "info")
    return redirect(url_for("transfer.index"))
