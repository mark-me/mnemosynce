"""Schedule management routes."""

import logging
import smtplib
import socket
import ssl
import threading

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

from web.auth import login_required
from web.setup_guard import setup_complete_required
from web.scheduler import (
    _run_backup,
    get_job_status,
    get_scheduler,
    TaskConfigError,
    is_run_active,
    load_schedule,
    load_task_names,
    load_task_schedule,
    release_run,
    remove_schedule,
    save_schedule,
    try_reserve_run,
)

logger = logging.getLogger(__name__)
bp = Blueprint("schedule", __name__, url_prefix="/schedule")


def _validate_cron(expr: str) -> str | None:
    from apscheduler.triggers.cron import CronTrigger

    parts = expr.strip().split()
    if len(parts) != 5:
        return "Cron expression must have exactly 5 fields: minute hour day month weekday"
    try:
        minute, hour, day, month, day_of_week = parts
        CronTrigger(minute=minute, hour=hour, day=day, month=month, day_of_week=day_of_week)
    except Exception as exc:
        return f"Invalid cron expression: {exc}"
    return None


@bp.route("/")
@login_required
@setup_complete_required
def index():
    """Render the standalone schedule management page in operations mode.

    This view is only reachable after setup is complete.  During the wizard,
    schedule configuration is handled by ``/setup/schedule`` instead.

    Requires completed setup; redirects to the wizard otherwise.

    Returns:
        Rendered ``web/schedule.html`` template.
    """
    app = current_app._get_current_object()
    return render_template(
        "web/schedule.html",
        global_cfg=load_schedule(app),
        status=get_job_status(app),
    )


@bp.route("/save", methods=["POST"])
@login_required
def save():
    app = current_app._get_current_object()
    cron = request.form.get("cron", "").strip()
    enabled = request.form.get("enabled") == "on"
    task_name = request.form.get("task_name") or None  # None = global schedule
    error = _validate_cron(cron)
    if error:
        flash(error, "danger")
        return redirect(url_for("schedule.index"))
    cfg = {"cron": cron, "enabled": enabled}
    try:
        save_schedule(app, cfg, task_name=task_name)
        scope = f"task '{task_name}'" if task_name else "global schedule"
        if enabled:
            flash(f"Schedule saved and active for {scope}: {cron}", "success")
        else:
            flash(f"Schedule saved but disabled for {scope}.", "info")
    except Exception as exc:
        flash(f"Could not save schedule: {exc}", "danger")
    next_url = request.args.get("next") or url_for("schedule.index")
    return redirect(next_url)


@bp.route("/remove", methods=["POST"])
@login_required
def remove():
    task_name = request.form.get("task_name") or None
    remove_schedule(current_app._get_current_object(), task_name=task_name)
    scope = f"task '{task_name}'" if task_name else "global schedule"
    flash(f"Schedule removed for {scope}.", "info")
    next_url = request.args.get("next") or url_for("schedule.index")
    return redirect(next_url)


def _check_gmail(app) -> str | None:
    """Test Gmail SMTP reachability and authentication before a backup run.

    Performs a quick SMTP SSL handshake and login attempt using the credentials
    configured in the Flask app.  Returns an error message string when the
    check fails, or ``None`` when credentials are valid.

    Args:
        app: The Flask application instance.

    Returns:
        str | None: A human-readable error message, or ``None`` on success.
    """
    sender = app.config.get("GMAIL_ADDRESS", "")
    password = app.config.get("GMAIL_PASSWORD", "")
    if not sender or not password:
        return "GMAIL_ADDRESS and GMAIL_PASSWORD are not set in the environment."
    try:
        socket.setdefaulttimeout(5)
        socket.getaddrinfo("smtp.gmail.com", 465)
    except OSError:
        return "Cannot reach smtp.gmail.com:465 — check network connectivity."
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as smtp:
            smtp.login(sender, password)
    except smtplib.SMTPAuthenticationError:
        return (
            "Gmail authentication failed — the app password in your environment "
            "is incorrect or has been revoked."
        )
    except Exception as exc:
        return f"Gmail SMTP error: {exc}"
    return None


@bp.route("/run-now", methods=["POST"])
@login_required
@setup_complete_required
def run_now():
    """Trigger a manual backup run in a background thread after pre-flight checks.

    Runs all tasks, or only the task named in the optional ``task`` form field
    (the start buttons on the dashboard send it).  An unknown task name is
    refused with a flash message.

    Requires completed setup so a backup cannot be triggered before the
    configuration and (if needed) SSH keys are in place.  Verifies that Gmail
    credentials are valid before starting, so the run does not fail at the
    email-report step.

    The run slot is reserved here, in the request, before the thread starts:
    two clicks at once, or a click during a scheduled run, get the "already in
    progress" message instead of a second, overlapping backup.

    Returns:
        A redirect to the progress page on success or when a backup is already
        running; on a pre-flight failure a redirect with a flash message to the
        dashboard (when a task was given) or the schedule page.
    """
    if is_run_active():
        flash("A backup run is already in progress.", "warning")
        return redirect(url_for("progress.index"))
    app = current_app._get_current_object()
    task_name = request.form.get("task") or None
    # Fixed pages, never the Referer header: that is set by the client.
    # Flash messages are rendered unescaped (some carry links), so anything
    # from the request or the config is escaped first.
    back = url_for("dashboard.index") if task_name else url_for("schedule.index")
    if task_name is not None:
        try:
            known = load_task_names(app)
        except TaskConfigError as exc:
            flash(f"Cannot start a task: {escape(str(exc))}", "danger")
            return redirect(back)
        if task_name not in known:
            flash(f"There is no task named '{escape(task_name)}' in the configuration.", "danger")
            return redirect(back)
    gmail_error = _check_gmail(app)
    if gmail_error:
        flash(escape(gmail_error), "danger")
        flash(
            "Fix your Gmail credentials in "
            '<a href="/connections/" class="alert-link">Settings → Connections</a> '
            "before running a backup.",
            "warning",
        )
        return redirect(back)

    if not try_reserve_run():
        flash("A backup run is already in progress.", "warning")
        return redirect(url_for("progress.index"))
    try:
        threading.Thread(
            target=_run_backup, args=(app, task_name), kwargs={"reserved": True},
            daemon=True, name="manual-backup",
        ).start()
    except Exception:
        release_run()
        raise
    # Redirect to progress page so the user can watch it live
    return redirect(url_for("progress.index"))


@bp.route("/status")
@login_required
@setup_complete_required
def status():
    """Return a JSON snapshot of the current scheduler and run state.

    Polled by the schedule page to update the "next run" display and the
    running indicator without a full page reload.

    Requires completed setup; redirects to the wizard otherwise.

    Returns:
        JSON object with scheduler status and a ``running`` flag that is true
        while any backup, scheduled or manual, is running.
    """
    return jsonify(get_job_status(current_app._get_current_object()))
