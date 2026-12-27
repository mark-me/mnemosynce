"""Trying a restore, and what came of it (``web.trials``).

POST /trials/task/<task>  — try a restore of a task now, and show its progress
GET  /trials/<id>         — a trial, with its files and databases
"""

from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, url_for

from backup_server.database import LogDB
from web import runs
from web import trials as trying
from web.auth import login_required
from web.config_file import read_config, task_named
from web.i18n import _
from web.messages import busy_text
from web.setup_guard import setup_complete_required

bp = Blueprint("trials", __name__, url_prefix="/trials")


@bp.route("/task/<task>", methods=["POST"])
@login_required
@setup_complete_required
def start(task: str):
    """Try a restore of a task, and the copy of the settings, in the background."""
    app = current_app._get_current_object()
    config = read_config(app)
    if task_named(config, task) is None:
        abort(404)
    plan = trying.trials(app, config, task)
    if not any(one.task for one in plan):
        flash(_("There is no snapshot of this task to try yet."), "warning")
    elif not runs.start_in_background(runs.run_trials, app, plan):
        flash(busy_text(), "warning")
    else:
        return redirect(url_for("activity.index"))
    return redirect(url_for("snapshots.task", task=task))


@bp.route("/<int:id_trial>")
@login_required
@setup_complete_required
def result(id_trial: int):
    """What a trial tried, and what came of each file and database."""
    db = Path(current_app.config["DB_PATH"])
    if not db.exists():
        abort(404)
    with LogDB(str(db)) as log_db:
        found = log_db.trials.get(id_trial)
    if found is None:
        abort(404)
    has_page = bool(found["task"]) and task_named(read_config(current_app), found["task"])
    return render_template("web/trial.html", trial=trying.shown(found), has_page=has_page)
