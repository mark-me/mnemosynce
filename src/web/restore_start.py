"""Start a restore that a page asks for, from the local store or the remote one."""

import threading
from pathlib import Path

from flask import current_app, flash, redirect, request, url_for
from werkzeug.wrappers import Response

from backup_server.restore import KEEP, MODES, Restore
from web import runs
from web.i18n import _


def start(plan: Restore, work_dir: Path, back: str) -> Response:
    """Start *plan* in the background, and show its progress. The form says in ``mode`` what
    happens to the current version.

    Args:
        work_dir: The task's folder in the local store, which names its lock.
        back: The page to go back to when it cannot start.
    """
    mode = request.form.get("mode", "")
    if mode not in MODES:
        flash(_("Choose what happens to the current version."), "warning")
        return redirect(back)
    plan.keep = mode == KEEP
    if not runs.try_reserve_run():
        flash(_("A backup or a restore is running; try again when it has finished."), "warning")
        return redirect(back)
    app = current_app._get_current_object()
    try:
        threading.Thread(target=runs.run_restore, args=(app, plan, work_dir),
                         daemon=True, name="restore").start()
    except Exception:
        runs.release_run()
        raise
    return redirect(url_for("activity.index"))
