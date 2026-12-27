"""The Activity page: what runs now, and below it what ran.

GET  /activity/         — the page: the run that is going, and the history, by page (all tasks,
                          or the one of ``?task=``)
GET  /activity/history  — the history alone, which the page puts in when a run ends
POST /activity/count    — count the runs from now, or all of them again

What runs now is kept up to date by ``static/js/progress.js``, from the addresses in
``web/routes/progress.py``.
"""

import logging
import time

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from backup_server.database import LogDB
from web.auth import login_required
from web.dashboard_data import get_summary, get_task_history
from web.i18n import _
from web.messages import run_shown
from web.run_state import state
from web.setup_guard import setup_complete_required

logger = logging.getLogger(__name__)
bp = Blueprint("activity", __name__, url_prefix="/activity")

_PAGE_SIZE = 25


@bp.route("/")
@login_required
@setup_complete_required
def index():
    """The page. ``?task=`` and ``?page=`` are about the history alone."""
    return render_template("web/activity.html", snap=run_shown(state.snapshot()), **_history())


@bp.route("/history")
@login_required
@setup_complete_required
def history():
    """The history alone, for the same ``?task=`` and ``?page=``."""
    return render_template("web/_history.html", **_history())


def _history() -> dict:
    """What the history shows, for the task and the page in the address."""
    db = current_app.config["DB_PATH"]
    task = request.args.get("task") or None
    summary = get_summary(db, task)
    page = max(1, request.args.get("page", 1, type=int))
    runs = get_task_history(db, task_name=task, limit=_PAGE_SIZE * page)
    # Simple pagination: re-slice — good enough for a personal tool
    return {
        "task_name": task,
        "runs": runs[_PAGE_SIZE * (page - 1) : _PAGE_SIZE * page],
        "summary": summary,
        "tasks": summary["tasks"],
        "page": page,
        "has_more": len(runs) == _PAGE_SIZE * page,
    }


@bp.route("/count", methods=["POST"])
@login_required
@setup_complete_required
def count_runs():
    """Count the runs in the history from now, or with ``again`` every run: those of the task in
    the ``task`` form field, or of all tasks without one. Only the numbers at the top of the
    history change; no run is deleted."""
    db = current_app.config["DB_PATH"]
    name = request.form.get("task")
    task = next((t for t in get_summary(db)["tasks"] if t == name), None)
    if (name and task is None) or not db.exists():
        return redirect(url_for("activity.index", _anchor="history"))
    again = "again" in request.form
    with LogDB(db) as log_db:
        log_db.count_runs_from(None if again else time.time(), task)
    logger.info("The history counts %s of %s", "every run" if again else "the runs from now",
                f"task '{task}'" if task else "all tasks")
    flash(_("Every backup counts again.") if again
          else _("The backups are counted from now. They are all still in the history."), "success")
    return redirect(url_for("activity.index", task=task, _anchor="history"))
