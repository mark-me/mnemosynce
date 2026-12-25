"""Schedule management routes."""

import logging
import smtplib
import threading

import yaml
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
from markupsafe import Markup, escape

from backup_server.config_file import DEFAULT_EMAIL_WHEN, WEEKDAYS, email_addresses
from web.auth import login_required
from web.config_text import TaskNotFound
from web.i18n import _
from web.mail import email_sender, find_configured_server, read_config
from web.messages import stored
from web.redirects import next_url
from web.routes.config_editor import _syntax_error
from web.scheduler import (
    TaskConfigError,
    _run_backup,
    get_job_status,
    is_run_active,
    load_email_settings,
    load_schedule,
    load_task_names,
    release_run,
    remove_schedule,
    save_email_settings,
    save_schedule,
    try_reserve_run,
)
from web.setup_guard import setup_complete_required

logger = logging.getLogger(__name__)
bp = Blueprint("schedule", __name__, url_prefix="/schedule")


def _validate_cron(expr: str) -> str | None:
    """An error message for a cron expression the scheduler cannot use, or None.

    Checked with the trigger the scheduler builds, so what is accepted here is
    what runs.
    """
    from web.scheduler import cron_trigger

    parts = expr.strip().split()
    if len(parts) != 5:
        return _("Cron expression must have exactly 5 fields: minute hour day month weekday")
    try:
        cron_trigger(expr)
    except Exception as exc:
        return _("Invalid cron expression: %(error)s", error=exc)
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
        email=load_email_settings(app),
        weekdays=WEEKDAYS,
        email_off=email_addresses(read_config(app)) is None,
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
        flash(_saved(task_name, cron, enabled), "success" if enabled else "info")
    except (yaml.YAMLError, LookupError, ValueError, OSError) as exc:
        flash(_not_saved(exc), "danger")
    return redirect(next_url("schedule.index"))


def _not_saved(exc: Exception) -> str:
    """Why the configuration could not be written, as a flash message, with a
    link to the editor where that is the place to put it right."""
    logger.warning("Nothing was written into the configuration: %s", exc)
    if isinstance(exc, TaskNotFound):
        return escape(_("There is no task '%(task)s' in the configuration any more.", task=exc))
    if isinstance(exc, OSError):
        return escape(_("Not saved: the configuration could not be read or written. The server "
                        "log has the details."))
    line = None
    text = _("Not saved: the configuration cannot be changed as it is.")
    if isinstance(exc, yaml.YAMLError):
        text = _("Not saved, as the configuration has a mistake.") + " " + _syntax_error(exc)
        mark = getattr(exc, "problem_mark", None)
        line = mark.line + 1 if mark else None
    return Markup('{} <a href="{}" class="alert-link">{}</a>').format(
        text, url_for("config_editor.editor", line=line), _("Open the configuration editor"))


def _saved(task_name: str | None, cron: str, enabled: bool) -> str:
    """What a saved schedule does, as a flash message, which is shown unescaped."""
    task = escape(task_name or "")
    if task_name and enabled:
        return _("Schedule of task '%(task)s' saved and active: %(cron)s", task=task, cron=cron)
    if task_name:
        return _("Schedule of task '%(task)s' saved, but disabled.", task=task)
    if enabled:
        return _("Global schedule saved and active: %(cron)s", cron=cron)
    return _("Global schedule saved, but disabled.")


@bp.route("/email", methods=["POST"])
@login_required
def save_email():
    """Save when reports are emailed: after every run, only when something
    failed, or in a weekly summary, with the summary's day and time."""
    app = current_app._get_current_object()
    when = request.form.get("email_when", "")
    day = request.form.get("email_summary_day", "")
    at = request.form.get("email_summary_time", "").strip()
    try:
        errors = save_email_settings(app, when, day, at)
    except (yaml.YAMLError, LookupError, ValueError, OSError) as exc:
        flash(_not_saved(exc), "danger")
        return redirect(next_url("schedule.index"))
    for error in errors:
        flash(escape(stored(error)), "danger")
    if not errors:
        flash(_email_saved(when), "success")
    return redirect(next_url("schedule.index"))


def _email_saved(when: str) -> str:
    return {
        "every_run": _("Saved: a report is emailed after every run."),
        "failures": _("Saved: a report is emailed only when something failed."),
        "weekly": _("Saved: a weekly summary is emailed, and a report when something failed."),
    }[when]


@bp.route("/remove", methods=["POST"])
@login_required
def remove():
    task_name = request.form.get("task_name") or None
    try:
        remove_schedule(current_app._get_current_object(), task_name=task_name)
    except (yaml.YAMLError, LookupError, ValueError, OSError) as exc:
        flash(_not_saved(exc), "danger")
        return redirect(next_url("schedule.index"))
    flash(_("Schedule of task '%(task)s' removed.", task=escape(task_name)) if task_name
          else _("Global schedule removed."), "info")
    return redirect(next_url("schedule.index"))


def _check_mail(app) -> str | None:
    """Log in to the mail server before a backup run, so the run does not
    fail to send its report.

    Only when a report will be emailed after every run: without addresses no
    email is sent, and with ``failures`` or
    ``weekly`` a run is started even when mail does not work, as most runs
    send nothing, and a failure to send is logged.

    Args:
        app: The Flask application instance.

    Returns:
        str | None: A human-readable error message, or ``None`` on success.
    """
    config = read_config(app)
    if config.get("email_when", DEFAULT_EMAIL_WHEN) != "every_run" \
            or email_addresses(config) is None:
        return None
    sender = email_sender(app, config)
    server, problem = find_configured_server(app, sender)
    if problem:
        return problem
    try:
        with server.connect(timeout=10) as smtp:
            server.log_in(smtp)
    except smtplib.SMTPAuthenticationError:
        return _("The mail server %(server)s refused the login of %(user)s: the password in "
                 "the environment variables is wrong, or no longer valid.",
                 server=stored(server.label), user=server.user)
    except (OSError, smtplib.SMTPException) as exc:
        return _("Cannot reach the mail server %(server)s: %(error)s",
                 server=stored(server.label), error=exc)
    return None


@bp.route("/run-now", methods=["POST"])
@login_required
@setup_complete_required
def run_now():
    """Trigger a manual backup run in a background thread after pre-flight checks.

    Runs all tasks, or only the tasks named in the optional ``task`` form
    fields: the start buttons on the dashboard send one, the warning of a
    missed run the tasks of its schedule. An unknown task name is refused with
    a flash message.

    Requires completed setup so a backup cannot be triggered before the
    configuration and (if needed) SSH keys are in place.  When every run is
    emailed, it first logs in to the mail server, so the run does not fail at
    the email-report step.

    The run slot is reserved here, in the request, before the thread starts:
    two clicks at once, or a click during a scheduled run, get the "already in
    progress" message instead of a second, overlapping backup.

    Returns:
        A redirect to the progress page on success or when a backup is already
        running; on a pre-flight failure a redirect with a flash message to the
        dashboard (when a task was given) or the schedule page.
    """
    if is_run_active():
        flash(_("A backup run is already in progress."), "warning")
        return redirect(url_for("progress.index"))
    app = current_app._get_current_object()
    task_names = [name for name in request.form.getlist("task") if name]
    # Fixed pages, never the Referer header: that is set by the client.
    # Flash messages are rendered unescaped (some carry links), so anything
    # from the request or the config is escaped first.
    back = url_for("dashboard.index") if task_names else url_for("schedule.index")
    if task_names:
        try:
            known = load_task_names(app)
        except TaskConfigError as exc:
            flash(_("Cannot start a task: %(error)s", error=escape(str(exc))), "danger")
            return redirect(back)
        unknown = next((name for name in task_names if name not in known), None)
        if unknown is not None:
            flash(_("There is no task named '%(task)s' in the configuration.",
                    task=escape(unknown)), "danger")
            return redirect(back)
    task_name = task_names[0] if len(task_names) == 1 else (task_names or None)
    mail_error = _check_mail(app)
    if mail_error:
        flash(escape(mail_error), "danger")
        flash(
            _("Fix the mail settings, and test them in "
              '<a href="%(url)s" class="alert-link">Settings → Connections</a> '
              "before running a backup.", url=url_for("connections.index")),
            "warning",
        )
        return redirect(back)

    if not try_reserve_run():
        flash(_("A backup run is already in progress."), "warning")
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
