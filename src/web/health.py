"""A health check, for Docker and for monitoring tools.

Two addresses answer without a login, with ``200`` when all is well and
``503`` when not, and a short JSON body:

- ``/health``: the web app answers and its scheduler runs. Docker's
  ``HEALTHCHECK`` asks it. A late backup does not fail it: restarting
  Mnemosynce would not fix a late backup.
- ``/health/backups``: the same, and no task is late, by the rule of the
  warning when backups stopped (:func:`web.stale.late_tasks`). For a
  monitoring tool such as Uptime Kuma.

The scheduler runs when it wrote its heartbeat (:mod:`web.missed_runs`)
recently: a scheduler that stopped or hangs no longer writes it.

The answers name no task, host or path, only counts: whoever can reach the
address learns nothing about the machines that are backed up. Neither
touches SSH or the snapshots, so a tool may ask every minute.
"""

import logging
import time
from pathlib import Path

from flask import Blueprint, current_app, jsonify

from web.missed_runs import HEARTBEAT_SECONDS, read_heartbeat
from web.scheduler import load_task_names
from web.setup_state import is_setup_complete
from web.stale import late_tasks

bp = Blueprint("health", __name__)
logger = logging.getLogger(__name__)

# The scheduler writes its heartbeat every minute; three missed in a row is not
# a busy moment.
HEARTBEAT_LIMIT = 3 * HEARTBEAT_SECONDS


def _answer(body: dict, healthy: bool):
    """The JSON answer, ``200`` or ``503``, never cached."""
    body = {"status": "ok" if healthy else "unhealthy", **body}
    response = jsonify(body)
    response.status_code = 200 if healthy else 503
    response.headers["Cache-Control"] = "no-store"
    return response


def scheduler_problem(app, now: float | None = None) -> str | None:
    """Why the scheduler does not run, or None when it does."""
    now = time.time() if now is None else now
    beat = read_heartbeat(Path(app.config["DATA_ROOT"]))
    if beat is None:
        return "The scheduler has not started"
    if now - beat > HEARTBEAT_LIMIT:
        return f"The scheduler has not run for {int((now - beat) // 60)} minutes"
    return None


def backups_status(app, now: float | None = None) -> tuple[dict, bool]:
    """The body of ``/health/backups`` and whether all is well."""
    problem = scheduler_problem(app, now)
    if problem:
        return {"reason": problem}, False
    if not is_setup_complete(app):
        return {"reason": "The setup is not finished"}, False
    try:
        tasks = len(load_task_names(app))
    except Exception:
        # The message of a broken config can name a task: not here
        return {"reason": "The configuration cannot be read"}, False
    late = len(late_tasks(app, now))
    body: dict[str, int | str] = {"tasks": tasks, "late": late}
    if late:
        noun = "task" if tasks == 1 else "tasks"
        verb = "has" if late == 1 else "have"
        body["reason"] = f"{late} of {tasks} {noun} {verb} had no successful backup for too long"
    return body, late == 0


@bp.route("/health")
def health():
    """Whether the web app and its scheduler run."""
    try:
        problem = scheduler_problem(current_app)
    except Exception:
        logger.exception("The health check failed")
        return _answer({"reason": "The check failed"}, False)
    return _answer({"reason": problem} if problem else {}, problem is None)


@bp.route("/health/backups")
def backups():
    """Whether the web app and its scheduler run, and no task is late."""
    try:
        body, healthy = backups_status(current_app._get_current_object())
    except Exception:
        logger.exception("The health check of the backups failed")
        return _answer({"reason": "The check failed"}, False)
    return _answer(body, healthy)
