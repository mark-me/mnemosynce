"""Dashboard routes.

All views require both authentication (``login_required``) and completed
setup (``setup_complete_required``).  Unauthenticated users are redirected
to the login page; users who have not finished the wizard are redirected
to ``/setup/``.

GET /dashboard/              — summary cards + per-task stats table
GET /dashboard/history       — paginated run history (all tasks or one task)
GET /dashboard/history/<task> — history filtered to one task
POST /dashboard/missed/dismiss — stop warning of a missed run
"""

import logging

from flask import Blueprint, current_app, redirect, render_template, request, url_for

from backup_server.database import LogDB
from web.auth import login_required
from web.dashboard_data import (
    format_duration,
    get_summary,
    get_task_durations,
    get_task_history,
    get_task_stats,
)
from web.missed_runs import missed_run_warnings
from web.run_state import state as run_state
from web.scheduler import TaskConfigError, is_run_active, load_task_names
from web.setup_guard import setup_complete_required
from web.stale import late_tasks

logger = logging.getLogger(__name__)
bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")

_PAGE_SIZE = 25


def _db_path():
    return current_app.config["DB_PATH"]


@bp.route("/")
@login_required
@setup_complete_required
def index():
    """Render the main dashboard with summary cards, per-task stats, and recent runs.

    Requires completed setup; redirects to the wizard otherwise.

    Returns:
        Rendered ``web/dashboard.html`` template.
    """
    db = _db_path()
    summary = get_summary(db)
    try:
        configured = load_task_names(current_app)
        config_error = None
    except TaskConfigError as exc:
        configured, config_error = [], str(exc)
    task_stats = _with_durations(
        _with_configured_tasks(get_task_stats(db), configured), get_task_durations(db)
    )
    # Show the 5 most recent runs inline on the dashboard
    recent = get_task_history(db, limit=5)
    return render_template(
        "web/dashboard.html",
        summary=summary,
        task_stats=task_stats,
        recent=recent,
        running=is_run_active(),
        run=run_state.snapshot(),
        config_error=config_error,
        missed=_missed_runs(db, configured),
        late=_late_tasks(),
    )


def _late_tasks() -> dict[str, dict]:
    """The tasks without a successful run for longer than their limit (see
    ``web.stale``); empty when that cannot be read, as the page must show."""
    try:
        return late_tasks(current_app._get_current_object())
    except Exception:
        logger.warning("Cannot work out which tasks are late", exc_info=True)
        return {}


def _missed_runs(db, configured: list[str]) -> list[dict]:
    """The missed-run warnings, each marked ``can_run`` when all its tasks are
    still in the config, so its Run now button can start them."""
    try:
        warnings = missed_run_warnings(db)
    except Exception:
        logger.warning("Cannot read the missed runs", exc_info=True)
        return []
    return [{**w, "can_run": all(t in configured for t in w["tasks"])} for w in warnings]


@bp.route("/missed/dismiss", methods=["POST"])
@login_required
@setup_complete_required
def dismiss_missed():
    """Stop warning of a missed run: the ``id`` form fields name its notices."""
    ids = [int(i) for i in request.form.getlist("id") if i.isdigit()]
    db = _db_path()
    if ids and db.exists():
        with LogDB(db) as log_db:
            log_db.dismiss_missed_runs(ids)
    return redirect(url_for("dashboard.index"))


def _with_configured_tasks(task_stats: list[dict], configured: list[str]) -> list[dict]:
    """Merge run statistics with the tasks in the config.

    Tasks in the config come first, in config order, each marked
    ``configured`` so the dashboard offers a start button; a task that has
    never run gets empty statistics.  Tasks found only in the history (removed
    or renamed since) follow, without a start button.

    Args:
        task_stats: Per-task statistics from ``get_task_stats``.
        configured: Task names from ``backup_config.yml``.

    Returns:
        One entry per task, with a ``configured`` flag added.
    """
    by_name = {t["task"]: t for t in task_stats}
    merged = []
    for name in configured:
        stats = by_name.pop(name, None) or {
            "task": name,
            "total_runs": 0,
            "successful": 0,
            "failed": 0,
            "success_rate": 0,
            "last_run_ts": "—",
        }
        merged.append({**stats, "configured": True})
    merged.extend({**t, "configured": False} for t in by_name.values())
    return merged


def _with_durations(task_stats: list[dict], durations: dict[str, dict]) -> list[dict]:
    """Add how long each task usually takes: ``usual`` for the run as a whole
    and ``usual_steps`` per step, as display strings ("" without history)."""
    result = []
    for t in task_stats:
        d = durations.get(t["task"])
        steps = (d or {}).get("steps", {})
        result.append({
            **t,
            "usual": format_duration(d["total"]) if d else "",
            "usual_steps": " · ".join(
                f"{step} {format_duration(secs)}" for step, secs in steps.items()
            ),
        })
    return result


@bp.route("/history")
@bp.route("/history/<task_name>")
@login_required
@setup_complete_required
def history(task_name: str = None):
    """Render a paginated run history, optionally filtered to one task.

    Requires completed setup; redirects to the wizard otherwise.

    Args:
        task_name (str | None): When provided, limits results to this task.

    Returns:
        Rendered ``web/history.html`` template.
    """
    db = _db_path()
    summary = get_summary(db)
    page = max(1, request.args.get("page", 1, type=int))
    runs = get_task_history(db, task_name=task_name, limit=_PAGE_SIZE * page)
    # Simple pagination: re-slice — good enough for a personal tool
    page_runs = runs[_PAGE_SIZE * (page - 1) : _PAGE_SIZE * page]
    has_more = len(runs) == _PAGE_SIZE * page
    return render_template(
        "web/history.html",
        task_name=task_name,
        runs=page_runs,
        tasks=summary["tasks"],
        page=page,
        has_more=has_more,
    )
