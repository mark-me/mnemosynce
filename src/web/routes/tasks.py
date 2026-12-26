"""The task form: add, edit and delete the tasks of backup_config.yml.

GET  /tasks/                 — the tasks, each with Edit
GET  /tasks/new              — the form for a new task
GET  /tasks/<name>/edit      — the form for a task
POST /tasks/save             — write the task (``old_name`` empty for a new one)
POST /tasks/check            — the form checked as it is typed, as JSON
GET  /tasks/<name>/delete    — what deleting a task means, to confirm
POST /tasks/<name>/delete    — delete it

The form and the config editor write the same file, through the same checks
(``config_editor._validate``) and the same save (``config_editor._write``):
a save is refused for the same reasons, kept in the history, leads to the
connection tests when a remote host changed, and registers the jobs again.
``web.task_form`` writes the task into the file and leaves the rest of it as
it was.
"""

import logging
import subprocess
from datetime import datetime
from pathlib import Path

import yaml
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from markupsafe import escape

from backup_server.dumps import DATABASES
from web import task_form
from web.auth import login_required
from web.clock import server_zone, show
from web.config_text import TaskNotFound, split_location
from web.i18n import _
from web.routes.config_editor import _check_local_paths, _config_path, _validate, _write
from web.scheduler import cron_trigger
from web.setup_guard import setup_complete_required
from web.setup_state import remote_locations

logger = logging.getLogger(__name__)
bp = Blueprint("tasks", __name__, url_prefix="/tasks")


def _text() -> str:
    path = _config_path()
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _parsed(text: str) -> dict:
    try:
        parsed = yaml.safe_load(text)
    except yaml.YAMLError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _tasks(parsed: dict) -> list[dict]:
    tasks = parsed.get("tasks")
    return [t for t in tasks if isinstance(t, dict)] if isinstance(tasks, list) else []


def _task_or_404(parsed: dict, name: str) -> dict:
    task = next((t for t in _tasks(parsed) if t.get("name") == name), None)
    if task is None:
        abort(404)
    return task


def _global_schedule(parsed: dict) -> dict | None:
    schedule = parsed.get("schedule")
    return schedule if isinstance(schedule, dict) and schedule.get("cron") else None


def _schedule_text(task: dict, parsed: dict) -> str:
    own = task.get("schedule") if isinstance(task.get("schedule"), dict) else None
    if own:
        return _("Own: %(cron)s", cron=own.get("cron")) if own.get("enabled") \
            else _("Not scheduled")
    glob = _global_schedule(parsed)
    if glob and glob.get("enabled"):
        return _("Global: %(cron)s", cron=glob.get("cron"))
    return _("Not scheduled")


# ----------------------------------------------------------------------------
# The list and the form
# ----------------------------------------------------------------------------

@bp.route("/")
@login_required
@setup_complete_required
def index():
    """The tasks, in the order of the configuration."""
    text = _text()
    parsed = _parsed(text)
    tasks = [{"name": t.get("name"), "source": t.get("dir_source"),
              "schedule": _schedule_text(t, parsed),
              "before": "before_backup" in t} for t in _tasks(parsed)]
    return render_template("web/tasks.html", tasks=tasks,
                           broken=bool(text.strip()) and not parsed)


def _render_form(values: dict, old_name: str | None, errors: list[str], status: int = 200):
    parsed = _parsed(_text())
    glob = _global_schedule(parsed)
    return render_template(
        "web/task_form.html",
        values=values,
        old_name=old_name,
        errors=errors,
        databases=DATABASES,
        dump_fields=task_form.DUMP_FIELDS,
        logins=[loc["target"] for loc in remote_locations(parsed)],
        global_schedule=glob,
        store=parsed.get("dir_backup_local"),
    ), status


@bp.route("/new")
@login_required
@setup_complete_required
def new():
    """The form for a new task."""
    return _render_form(task_form.form_values(None), None, [])


@bp.route("/<name>/edit")
@login_required
@setup_complete_required
def edit(name: str):
    """The form for the task ``name``."""
    task = _task_or_404(_parsed(_text()), name)
    return _render_form(task_form.form_values(task), name, [])


def _written(form, apply=task_form.apply) -> tuple[str | None, list[str]]:
    """The configuration with the posted task in it, and the errors of the
    editor's checks; no text when it cannot be written at all. ``apply``
    writes it: ``task_form.apply_setup`` for the setup wizard."""
    text = _text()
    parsed = _parsed(text)
    old_name = form.get("old_name") or None
    current = _task_or_404(parsed, old_name) if old_name else None
    glob = _global_schedule(parsed)
    values = task_form.task_values(form, current, glob.get("cron") if glob else None)
    try:
        written = apply(text, old_name, values)
    except TaskNotFound:
        return None, [_("There is no task '%(task)s' in the configuration any more.",
                        task=old_name)]
    except Exception as exc:  # no list of tasks, or a file that is not YAML
        logger.warning("Cannot write a task into the configuration: %s", exc)
        return None, [_("The task cannot be written into the configuration as it is. "
                        "Open the configuration editor to fix the file.")]
    return written, _validate(written)


@bp.route("/save", methods=["POST"])
@login_required
@setup_complete_required
def save():
    """Write the task, checked as a save in the editor is."""
    written, errors = _written(request.form)
    if written is None or errors:
        old_name = request.form.get("old_name") or None
        values = {k: request.form.get(k, "") for k in task_form.form_values(None)}
        return _render_form(values, old_name, errors, 422)
    name = request.form.get("name", "").strip()
    return _write(written, "task_form", _("Task '%(task)s' saved.", task=escape(name)),
                  done="tasks.index")


# ----------------------------------------------------------------------------
# Checked as you type
# ----------------------------------------------------------------------------

def _trusted(host: str) -> bool:
    """Whether known_hosts has a key for ``host``, as the connection test
    page trusts one."""
    known_hosts = Path(current_app.config["DATA_ROOT"]) / "ssh" / "known_hosts"
    if not known_hosts.exists():
        return False
    try:
        check = subprocess.run(["ssh-keygen", "-F", host, "-f", str(known_hosts)],
                               capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return check.returncode == 0


def untrusted_host_notes(location) -> list[dict]:
    """The note for a folder on another machine, ``user@host:/path``, whose
    host key is not trusted yet; none for a folder on this server."""
    kind, login, _path = split_location(location)
    host = login.rsplit("@", 1)[1] if kind == "remote" else ""
    if not host or _trusted(host):
        return []
    return [{"text": _("Mnemosynce has no trusted host key for %(host)s yet: "
                       "trust it and test the connection.", host=host),
             "link": url_for("connections.index"), "link_text": _("Connections")}]


def _next_runs(cron: str, count: int = 3) -> list[str]:
    try:
        trigger = cron_trigger(cron)
    except Exception:
        return []
    runs, previous, now = [], None, datetime.now(server_zone())
    for _number in range(count):
        moment = trigger.get_next_fire_time(previous, now)
        if moment is None:
            break
        runs.append(show(moment, weekday=True))
        previous, now = moment, moment
    return runs


def _notes(form) -> list[dict]:
    """What the form says about the task as typed besides the errors: each
    with ``text``, and ``link`` and ``link_text`` where it is put right."""
    notes = []
    old_name = form.get("old_name") or ""
    name = (form.get("name") or "").strip()
    if old_name and name and name != old_name:
        notes.append({"text": _(
            "Renaming starts the task afresh as '%(new)s': a new task folder and a new run "
            "history. The snapshots of '%(old)s' stay where they are, under the old name, "
            "until you remove them.", new=name, old=old_name)})
    if form.get("source_kind") == "remote":
        notes += untrusted_host_notes(f"{(form.get('source_login') or '').strip()}:")
    return notes


def _missing_source(written: str, name: str) -> list[dict]:
    """The editor's warning for the task's local folder, when it is not
    there: checked on the configuration as it would be written, as a save in
    the editor checks it."""
    task = next((t for t in _tasks(_parsed(written)) if t.get("name") == name), None)
    return [{"text": w} for w in _check_local_paths({"tasks": [task]})] if task else []


@bp.route("/check", methods=["POST"])
@login_required
@setup_complete_required
def check():
    """The form as typed, checked: ``errors`` as a save would give them,
    ``notes``, and ``next_runs`` of the schedule it would have."""
    form = request.form
    written, errors = _written(form)
    schedule = form.get("schedule_kind")
    cron = (form.get("cron") or "").strip()
    if schedule == "global":
        glob = _global_schedule(_parsed(_text()))
        cron = glob.get("cron") if glob and glob.get("enabled") else ""
    return jsonify({
        "errors": errors,
        "notes": _notes(form) + (_missing_source(written, (form.get("name") or "").strip())
                                 if written else []),
        "next_runs": _next_runs(cron) if schedule != "none" and cron else [],
    })


# ----------------------------------------------------------------------------
# Deleting a task
# ----------------------------------------------------------------------------

@bp.route("/<name>/delete", methods=["GET", "POST"])
@login_required
@setup_complete_required
def delete(name: str):
    """What deleting the task means, and on POST deleting it. Its snapshots
    stay where they are."""
    text = _text()
    parsed = _parsed(text)
    _task_or_404(parsed, name)
    if request.method == "GET":
        stores = [f"{store}/{name}" for store in (parsed.get("dir_backup_local"),
                                                  parsed.get("dir_backup_remote")) if store]
        return render_template("web/task_delete.html", name=name, stores=stores)
    written = task_form.delete(text, name)
    if errors := _validate(written):
        for error in errors:
            flash(escape(error), "danger")
        return redirect(url_for("tasks.index"))
    return _write(written, "task_form", _("Task '%(task)s' deleted; its snapshots are kept.",
                                           task=escape(name)),
                  done="tasks.index")
