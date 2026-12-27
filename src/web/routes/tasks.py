"""The task form: add, edit and delete the tasks of backup_config.yml.

GET  /tasks/                 — the tasks, each with Edit
GET  /tasks/new              — the form for a new task
GET  /tasks/<name>/edit      — the form for a task
POST /tasks/save             — write the task (``old_name`` empty for a new one)
POST /tasks/check            — the form checked as it is typed, as JSON
POST /tasks/look             — the databases, apps and large files in the source, as JSON
POST /tasks/known            — the large files that the snapshots tell of, as JSON
POST /tasks/<name>/look      — the same for a task in the configuration
GET  /tasks/<name>/delete    — what deleting a task means, to confirm
POST /tasks/<name>/delete    — delete it

The form and the config editor write the same file, through the same checks
and the same save (``web.config_save``):
a save is refused for the same reasons, kept in the history, leads to the
connection tests when a remote host changed, and registers the jobs again.
``web.task_form`` writes the task into the file and leaves the rest of it as
it was.
"""

import logging
from datetime import datetime

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from markupsafe import escape

from backup_server.retention import policy_of
from web import more_settings, task_form
from web.auth import login_required
from web.clock import server_zone, show
from web.config_file import read_config, read_file, tasks_of
from web.config_forms import (
    global_schedule,
    missing_source,
    removal_notes,
    task_or_404,
    to_confirm,
    untrusted_host_notes,
    written_task,
)
from web.config_save import config_errors, save_config
from web.found_in_source import known_of, look_in
from web.i18n import _
from web.redirects import next_endpoint
from web.scheduler import cron_trigger, schedule_of
from web.setup_guard import setup_complete_required
from web.setup_state import remote_locations

logger = logging.getLogger(__name__)
bp = Blueprint("tasks", __name__, url_prefix="/tasks")


def _schedule_text(task: dict, parsed: dict) -> str:
    follows, cron = schedule_of(task, parsed.get("schedule"))
    if follows == "none":
        return _("Not scheduled")
    return _("Own: %(cron)s", cron=cron) if follows == "own" else _("Global: %(cron)s", cron=cron)


# ----------------------------------------------------------------------------
# The list and the form
# ----------------------------------------------------------------------------

@bp.route("/")
@login_required
@setup_complete_required
def index():
    """The tasks, in the order of the configuration."""
    file = read_file(current_app)
    parsed = file.settings
    tasks = [{"name": t.get("name"), "source": t.get("dir_source"),
              "schedule": _schedule_text(t, parsed),
              "before": "before_backup" in t} for t in tasks_of(parsed)]
    look_in = [{"name": task["name"], "source": task["source"],
                "look": url_for("tasks.look_in_saved", name=task["name"]),
                "edit": url_for("tasks.edit", name=task["name"])}
               for task in tasks if task["name"]]
    return render_template("web/tasks.html", tasks=tasks, look_in=look_in,
                           broken=bool(file.error or file.text.strip()) and not parsed)


def _more_is_wrong(form, errors: list[str]) -> bool:
    return more_settings.is_wrong(more_settings.TASK_FIELDS, form, errors, written_task)


def _render_form(values: dict, old_name: str | None, errors: list[str], status: int = 200,
                 confirm: dict | None = None):
    parsed = read_config(current_app)
    glob = global_schedule(parsed)
    return render_template(
        "web/task_form.html",
        values=values,
        old_name=old_name,
        errors=errors,
        confirm=confirm,
        counts=policy_of(parsed),
        more_text=more_settings.of_task(values),
        more_open=_more_is_wrong(values, errors) or bool(confirm and confirm["removed"]),
        **task_form.before_context(values),
        logins=[loc["target"] for loc in remote_locations(parsed)],
        global_schedule=glob,
        store=parsed.get("dir_backup_local"),
        back=next_endpoint("tasks.index"),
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
    task = task_or_404(read_config(current_app), name)
    return _render_form(task_form.form_values(task), name, [])


@bp.route("/save", methods=["POST"])
@login_required
@setup_complete_required
def save():
    """Write the task, checked as a save in the editor is, and go back to the page the form was
    opened from: the tasks, or the Schedule page with ``?next=``. Numbers that keep less are
    written only after that was confirmed."""
    written, errors = written_task(request.form)
    old_name = request.form.get("old_name") or None
    if written is None or errors:
        return _render_form(task_form.typed_values(request.form), old_name, errors, 422)
    if confirm := to_confirm(written):
        return _render_form(task_form.typed_values(request.form), old_name, [], 422,
                            {**confirm, "notes": _notes(request.form)})
    name = request.form.get("name", "").strip()
    return save_config(written, "task_form", _("Task '%(task)s' saved.", task=escape(name)),
                       done=next_endpoint("tasks.index"))


# ----------------------------------------------------------------------------
# Checked as you type
# ----------------------------------------------------------------------------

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


@bp.route("/check", methods=["POST"])
@login_required
@setup_complete_required
def check():
    """The form as typed, checked: ``errors`` as a save would give them,
    ``notes``, ``next_runs`` of the schedule it would have, and ``more``: what the folded
    part says, and whether an error is in it."""
    form = request.form
    written, errors = written_task(form)
    schedule = form.get("schedule_kind")
    cron = (form.get("cron") or "").strip()
    if schedule == "global":
        glob = global_schedule(read_config(current_app))
        cron = glob.get("cron") if glob and glob.get("enabled") else ""
    return jsonify({
        "errors": errors,
        "more": {"text": more_settings.of_task(form), "wrong": _more_is_wrong(form, errors)},
        "notes": _notes(form) + (missing_source(written, (form.get("name") or "").strip())
                                 if written else [])
        + (removal_notes(written) if not errors else []),
        "next_runs": _next_runs(cron) if schedule != "none" and cron else [],
    })


@bp.route("/look", methods=["POST"])
@login_required
@setup_complete_required
def look():
    """The databases, apps and large files in the source of the form as typed, with what to do
    about them; null without a source. It only reads, and takes up to ``look.TIME_LIMIT``
    seconds."""
    return jsonify(look_in(_typed_task(), request.form.get("old_name")))


@bp.route("/known", methods=["POST"])
@login_required
@setup_complete_required
def known():
    """What the snapshots of the task say about its large files, which is there at once."""
    return jsonify({"found": known_of(_typed_task(), request.form.get("old_name"))})


def _typed_task() -> dict:
    values = task_form.task_values(request.form)
    return {name: value for name, value in values.items() if value is not None}


@bp.route("/<name>/look", methods=["POST"])
@login_required
@setup_complete_required
def look_in_saved(name: str):
    """The same for a task in the configuration, for the button on the Tasks page."""
    return jsonify(look_in(task_or_404(read_config(current_app), name), name))


# ----------------------------------------------------------------------------
# Deleting a task
# ----------------------------------------------------------------------------

@bp.route("/<name>/delete", methods=["GET", "POST"])
@login_required
@setup_complete_required
def delete(name: str):
    """What deleting the task means, and on POST deleting it. Its snapshots
    stay where they are."""
    file = read_file(current_app)
    parsed = file.settings
    task_or_404(parsed, name)
    if request.method == "GET":
        stores = [f"{store}/{name}" for store in (parsed.get("dir_backup_local"),
                                                  parsed.get("dir_backup_remote")) if store]
        return render_template("web/task_delete.html", name=name, stores=stores)
    written = task_form.delete(file.text, name)
    if errors := config_errors(written):
        for error in errors:
            flash(escape(error), "danger")
        return redirect(url_for("tasks.index"))
    return save_config(written, "task_form",
                       _("Task '%(task)s' deleted; its snapshots are kept.", task=escape(name)),
                       done="tasks.index")
