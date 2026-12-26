"""Dashboard routes.

All views require both authentication (``login_required``) and completed
setup (``setup_complete_required``).  Unauthenticated users are redirected
to the login page; users who have not finished the wizard are redirected
to ``/setup/``.

GET /dashboard/              — how the backups are now, the last result per task, recent runs
GET /dashboard/history       — the runs counted and listed, by page (all tasks or one task)
GET /dashboard/history/<task> — history filtered to one task
POST /dashboard/history/count — count the runs from now, or all of them again
POST /dashboard/missed/dismiss — stop warning of a missed run
POST /dashboard/store/accept — use a store that is not the one used before
POST /dashboard/source/accept — back up a source that has no files any more
"""

import logging
import time
from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from backup_server.database import LOCAL, REMOTE, LogDB
from backup_server.space import retention
from web.auth import login_required
from web.clock import show_unix
from web.config_file import read_config
from web.dashboard_data import (
    format_bytes,
    format_duration,
    get_last_results,
    get_summary,
    get_task_durations,
    get_task_history,
)
from web.dashboard_now import now_line
from web.i18n import _
from web.messages import run_shown, step_name
from web.missed_runs import missed_run_warnings
from web.run_state import state as run_state
from web.runs import is_run_active
from web.scheduler import TaskConfigError, get_job_status, load_task_names
from web.setup_guard import setup_complete_required
from web.stale import late_tasks
from web.store import local_store, remote_store
from web.tell import nobody_told

logger = logging.getLogger(__name__)
bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")

_PAGE_SIZE = 25


def _db_path():
    return current_app.config["DB_PATH"]


@bp.route("/")
@login_required
@setup_complete_required
def index():
    """Render the main dashboard: how the backups are now, the warnings, the last result per
    task, and the recent runs.

    Requires completed setup; redirects to the wizard otherwise.

    Returns:
        Rendered ``web/dashboard.html`` template.
    """
    db = _db_path()
    try:
        configured = load_task_names(current_app)
        config_error = None
    except TaskConfigError as exc:
        configured, config_error = [], str(exc)
    results = get_last_results(db)
    missed, late, stores = _missed_runs(db, configured), _late_tasks(), _stores()
    refused_stores, empty_sources = _refused_stores(db), _empty_sources(db)
    warned = {*late, *(source["task"] for source in empty_sources),
              *(task for run in missed for task in run["tasks"])}
    warned_stores = {store["which"] for store in refused_stores
                     + [store for store in stores if store["warning"]]}
    return render_template(
        "web/dashboard.html",
        now=now_line(configured, results, warned, warned_stores, _planned()),
        tasks=_with_space(_with_durations(
            _task_rows(results, configured), get_task_durations(db)), _last_space(db)),
        # The 5 most recent runs
        recent=get_task_history(db, limit=5),
        running=is_run_active(),
        run=run_shown(run_state.snapshot()),
        config_error=config_error,
        missed=missed,
        late=late,
        stores=stores,
        refused_stores=refused_stores,
        empty_sources=empty_sources,
        nobody_told=nobody_told(current_app._get_current_object()),
    )


def _late_tasks() -> dict[str, dict]:
    """The tasks without a successful run for longer than their limit (see
    ``web.stale``); empty when that cannot be read, as the page must show."""
    try:
        return late_tasks(current_app._get_current_object())
    except Exception:
        logger.warning("Cannot work out which tasks are late", exc_info=True)
        return {}


def _stores() -> list[dict]:
    """The local and the remote store's space and pace (see ``web.store``),
    each left out when it was not counted yet or cannot be read, as the page
    must show."""
    stores = []
    for which, find in (("local", local_store), ("remote", remote_store)):
        try:
            found = find(current_app._get_current_object())
        except Exception:
            logger.warning("Cannot work out the space of the %s store", which, exc_info=True)
            continue
        if found:
            stores.append(found)
    return stores


def _configured_stores() -> dict[str, str]:
    """The stores in the configuration, by ``local`` and ``remote``."""
    config = read_config(current_app)
    stores = {LOCAL: config.get("dir_backup_local"), REMOTE: config.get("dir_backup_remote")}
    return {which: store for which, store in stores.items() if store and isinstance(store, str)}


def _refused_stores(db) -> list[dict]:
    """The configured stores that backups are not written to, as they are not the
    ones used before (``backup_server.store_marker``)."""
    if not db.exists():
        return []
    try:
        with LogDB(db) as log_db:
            return [{"which": which, "path": store, "since": show_unix(missing)}
                    for which, store in _configured_stores().items()
                    if (missing := log_db.store_marker(store)["dt_missing"])]
    except Exception:
        logger.warning("Cannot read which stores are refused", exc_info=True)
        return []


@bp.route("/store/accept", methods=["POST"])
@login_required
@setup_complete_required
def accept_store():
    """Use a store that is not the one used before: the ``store`` form field is its path,
    which must still be a store of the configuration and be refused."""
    store = request.form.get("store", "")
    db = _db_path()
    if store in _configured_stores().values() and db.exists():
        with LogDB(db) as log_db:
            if log_db.store_marker(store)["dt_missing"]:
                log_db.accept_store(store)
                logger.info("The store %s is accepted as it is", store)
                flash(_("The next backup uses %(store)s as it is.", store=store), "success")
    return redirect(url_for("dashboard.index"))


def _configured_sources() -> dict[str, str]:
    """The source of each task in the configuration, by the task's name."""
    tasks = read_config(current_app).get("tasks")
    return {task["name"]: task["dir_source"]
            for task in (tasks if isinstance(tasks, list) else [])
            if isinstance(task, dict) and isinstance(task.get("name"), str)
            and isinstance(task.get("dir_source"), str)}


def _empty_sources(db) -> list[dict]:
    """The configured tasks of which no backup is made, as their source has no
    files while the newest snapshot has (``BackupTask``)."""
    if not db.exists():
        return []
    try:
        with LogDB(db) as log_db:
            return [{"task": task, "path": source, "since": show_unix(empty)}
                    for task, source in _configured_sources().items()
                    if (empty := log_db.empty_source(task, source)["dt_empty"])]
    except Exception:
        logger.warning("Cannot read which sources are empty", exc_info=True)
        return []


@bp.route("/source/accept", methods=["POST"])
@login_required
@setup_complete_required
def accept_source():
    """Back up a source without files, once: the ``task`` and ``source`` form fields name
    it, which must still be so in the configuration, and be refused."""
    task, source = request.form.get("task", ""), request.form.get("source", "")
    db = _db_path()
    if _configured_sources().get(task) == source and db.exists():
        with LogDB(db) as log_db:
            if log_db.empty_source(task, source)["dt_empty"]:
                log_db.accept_source(task, source)
                logger.info("The empty source %s of task '%s' is accepted", source, task)
                flash(_("The next backup of %(task)s makes a snapshot, also when the source has "
                        "no files.", task=task), "success")
    return redirect(url_for("dashboard.index"))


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


def _planned() -> list[tuple[datetime, str]]:
    """The next run of each task that has one; empty when it cannot be read."""
    try:
        return [(datetime.fromisoformat(task["next_run_iso"]), task["name"])
                for task in get_job_status(current_app._get_current_object())["tasks"]
                if task["next_run_iso"]]
    except Exception:
        logger.warning("Cannot read when the next backups are", exc_info=True)
        return []


def _task_rows(results: dict[str, dict], configured: list[str]) -> list[dict]:
    """A row per task: its name, how its last backup went (``get_last_results``), and whether it
    is ``configured``, so the dashboard offers a start button.

    The tasks in the config come first, in its order, also those that never ran. Tasks found
    only in the history, removed or renamed since, follow.
    """
    names = configured + sorted(set(results) - set(configured))
    return [{"task": name, "configured": name in configured,
             **results.get(name, {"last": None, "counts": None})} for name in names]


def _with_durations(rows: list[dict], durations: dict[str, dict]) -> list[dict]:
    """Add how long each task usually takes: ``usual`` for the run as a whole
    and ``usual_steps`` per step, as display strings ("" without history)."""
    result = []
    for t in rows:
        d = durations.get(t["task"])
        steps = (d or {}).get("steps", {})
        result.append({
            **t,
            "usual": format_duration(d["total"]) if d else "",
            "usual_steps": " · ".join(
                f"{step_name(step)} {format_duration(secs)}" for step, secs in steps.items()
            ),
        })
    return result


def _last_space(db) -> dict[str, dict]:
    """Per task its last counting of the space; empty when it cannot be read."""
    if not db.exists():
        return {}
    try:
        with LogDB(db) as log_db:
            return log_db.last_space()
    except Exception:
        logger.warning("Cannot read the space of the tasks", exc_info=True)
        return {}


def _with_space(rows: list[dict], spaces: dict[str, dict]) -> list[dict]:
    """Add the space a task's snapshots take, ``space`` and ``space_full``, as
    display strings ("" when it was not counted yet)."""
    result = []
    for t in rows:
        space = spaces.get(t["task"])
        result.append({
            **t,
            "space": format_bytes(space["used"]) if space else "",
            "space_full": format_bytes(space["full_copies"]) if space else "",
        })
    return result


@bp.route("/space/<task_name>")
@login_required
@setup_complete_required
def space(task_name: str):
    """The space a task's snapshots take, as counted after its last backup:
    what the task takes, what it would take as full copies, and per snapshot
    what it added, what deleting it would free, and the retention rules that
    keep it and until when. Of the local store, or with ``?store=remote`` of
    the remote one."""
    db = _db_path()
    chosen = REMOTE if request.args.get("store") == REMOTE else LOCAL
    stores = {}
    for which in (LOCAL, REMOTE):
        totals, snapshots = None, []
        if db.exists():
            with LogDB(db) as log_db:
                totals = log_db.last_space(which).get(task_name)
                snapshots = log_db.snapshot_space(task_name, which)
        stores[which] = _store_space(totals, snapshots)
    return render_template("web/task_space.html", task_name=task_name,
                           which=chosen, summary=stores[chosen]["summary"],
                           snapshots=stores[chosen]["rows"], errors=stores[chosen]["errors"],
                           remote_incomplete=bool(stores[REMOTE]["errors"]))


def _store_space(totals: dict | None, snapshots: list[dict]) -> dict:
    """A task's space on one store, for the page: ``summary`` (None before
    its first count), ``rows`` (its snapshots) and ``errors`` (what the
    remote store's last count could not count). A figure not counted shows
    as a dash."""
    kept = retention([s["snapshot"] for s in snapshots])
    rows = [{
        **s,
        "added_text": format_bytes(s["added"]),
        "freed_text": format_bytes(s["freed"]),
        "kept": kept.get(s["snapshot"]),
    } for s in snapshots]
    if not totals:
        return {"summary": None, "rows": rows, "errors": []}
    full = totals["full_copies"]
    added = [s["added"] for s in snapshots]
    saved = None
    if full is not None and None not in added:
        # What the snapshots take together, each file once: without the task's
        # logs, which are in its folder but in no snapshot
        saved = max(0, full - sum(added))
    summary = {
        "used": format_bytes(totals["used"]),
        "full_copies": format_bytes(full),
        "saved": format_bytes(saved),
        "saved_share": round(100 * saved / full) if saved is not None and full else 0,
        "has_saved": saved is not None,
        "snapshots": totals["snapshots"],
        "counted": show_unix(totals["dt_counted"]),
        "store_free": format_bytes(totals["store_free"]),
        "store_size": format_bytes(totals["store_size"]),
        "has_store": totals["store_size"] is not None,
    }
    return {"summary": summary, "rows": rows, "errors": totals.get("errors") or []}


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
    summary = get_summary(db, task_name)
    page = max(1, request.args.get("page", 1, type=int))
    runs = get_task_history(db, task_name=task_name, limit=_PAGE_SIZE * page)
    # Simple pagination: re-slice — good enough for a personal tool
    page_runs = runs[_PAGE_SIZE * (page - 1) : _PAGE_SIZE * page]
    has_more = len(runs) == _PAGE_SIZE * page
    return render_template(
        "web/history.html",
        task_name=task_name,
        runs=page_runs,
        summary=summary,
        tasks=summary["tasks"],
        page=page,
        has_more=has_more,
    )


@bp.route("/history/count", methods=["POST"])
@login_required
@setup_complete_required
def count_runs():
    """Count the runs in the history from now, or with ``again`` every run: those of the task in
    the ``task`` form field, or of all tasks without one. Only the numbers at the top of the
    history change; no run is deleted."""
    db = _db_path()
    name = request.form.get("task")
    task = next((t for t in get_summary(db)["tasks"] if t == name), None)
    if (name and task is None) or not db.exists():
        return redirect(url_for("dashboard.history"))
    again = "again" in request.form
    with LogDB(db) as log_db:
        log_db.count_runs_from(None if again else time.time(), task)
    logger.info("The history counts %s of %s", "every run" if again else "the runs from now",
                f"task '{task}'" if task else "all tasks")
    flash(_("Every backup counts again.") if again
          else _("The backups are counted from now. They are all still in the history."), "success")
    return redirect(url_for("dashboard.history", task_name=task))
