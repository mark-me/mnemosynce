"""Setup wizard routes.

Provides a five-step guided setup flow for first-time users:

    Step 1 — Stores and email  (/setup/stores)
    Step 2 — Tasks             (/setup/tasks)
    Step 3 — SSH Keys          (/setup/ssh-keys)   skipped when no remote sources
    Step 4 — Connections       (/setup/connections) skipped when no remote sources
    Step 5 — Schedule          (/setup/schedule)

The first two steps are forms. The YAML editor (/setup/config) is there for
who wants to write the configuration, and for one that the forms cannot read.

The wizard is entered automatically when
:func:`web.setup_state.is_setup_complete` returns ``False``.  Setup finishes
via **either** path:

- All automatic checks pass simultaneously (detected on the next request
  via :func:`web.setup_state.get_setup_status`), or
- The user clicks "Finish setup" on the final step, once there is a task, which calls
  :func:`web.setup_state.mark_setup_complete`, which stores it in the data folder.

Each wizard step reuses the underlying route logic (general, config editor, SSH keys,
connections, schedule) but renders inside ``wizard_base.html`` which provides
the stepper header and suppresses the standard operations navbar.
"""

from __future__ import annotations

import logging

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
from markupsafe import escape

from backup_server.config_file import email_addresses
from web import settings_form, task_form
from web.auth import login_required
from web.config_text import add_task
from web.i18n import N_, _
from web.mail import read_config, server_label
from web.routes import general
from web.routes import tasks as task_pages
from web.routes.config_editor import _config_path, _read_raw, _validate, _write
from web.routes.connections import notifications
from web.routes.ssh_keys import _config_hosts, _list_keys, remote_store
from web.scheduler import get_job_status, load_schedule
from web.setup_state import (
    connection_targets,
    get_setup_status,
    is_setup_complete,
    mark_setup_complete,
    mark_setup_unfinished,
    remote_locations,
    was_finished,
)


def _parse_remote_hosts() -> list[dict]:
    """The remote hosts in the current config, each with ``user``, ``host``,
    ``path``, ``target`` (``user@host``) and ``tested``: the same hosts the
    connection check of the setup status asks for."""
    return connection_targets(current_app._get_current_object())

logger = logging.getLogger(__name__)

bp = Blueprint("setup", __name__, url_prefix="/setup")

# Ordered wizard step definitions.  ``id`` must match a key in the
# setup_status dict returned by :func:`web.setup_state.get_setup_status`.
WIZARD_STEPS: list[dict] = [
    {
        "id": "stores",
        "label": N_("Stores and email"),
        "icon": "bi-hdd",
        "route": "setup.step_stores",
    },
    {
        "id": "tasks",
        "label": N_("Tasks"),
        "icon": "bi-list-check",
        "route": "setup.step_tasks",
    },
    {
        "id": "ssh_key",
        "label": N_("SSH Keys"),
        "icon": "bi-key",
        "route": "setup.step_ssh_keys",
    },
    {
        "id": "connection",
        "label": N_("Connections"),
        "icon": "bi-wifi",
        "route": "setup.step_connections",
    },
    {
        "id": "schedule",
        "label": N_("Schedule"),
        "icon": "bi-clock-history",
        "route": "setup.step_schedule",
    },
]


def _visible_steps(has_remote: bool) -> list[dict]:
    """Return the wizard steps that apply given the current config.

    SSH Keys and Connections are omitted when the backup configuration
    contains only local source paths — there is no remote host to key into.

    Args:
        has_remote (bool): Whether the current config has any remote sources.

    Returns:
        list[dict]: Ordered list of step descriptors that should be shown.
    """
    if has_remote:
        return WIZARD_STEPS
    return [s for s in WIZARD_STEPS if s["id"] not in ("ssh_key", "connection")]


def _current_step_index(status: dict, steps: list[dict]) -> int:
    """Return the index of the first incomplete step in the visible list.

    If all steps are satisfied the index of the last step is returned so the
    user sees the final page with the "Finish setup" button.

    Args:
        status (dict): Output of :func:`web.setup_state.get_setup_status`.
        steps (list[dict]): The ordered visible steps for this session.

    Returns:
        int: Zero-based index of the first incomplete step, or the last step
        index when all steps are done.
    """
    for i, step in enumerate(steps):
        if not status.get(step["id"], False):
            return i
    return len(steps) - 1


def _step_context(status: dict) -> dict:
    """Build the template context shared by all wizard step pages.

    Args:
        status (dict): Output of :func:`web.setup_state.get_setup_status`.

    Returns:
        dict: Template variables for the stepper header and step navigation.
    """
    steps = _visible_steps(status["has_remote_sources"])
    current_idx = _current_step_index(status, steps)
    return {
        "wizard_steps": steps,
        "wizard_current": current_idx,
        "setup_status": status,
    }


def _next_url(status: dict, current_step_id: str) -> str | None:
    """Return the URL for the next wizard step after ``current_step_id``.

    Args:
        status (dict): Output of :func:`web.setup_state.get_setup_status`.
        current_step_id (str): The ``id`` of the step currently being rendered.

    Returns:
        str | None: URL of the next step, or ``None`` when this is the last
        step and setup is not yet complete.
    """
    steps = _visible_steps(status["has_remote_sources"])
    ids = [s["id"] for s in steps]
    try:
        idx = ids.index(current_step_id)
    except ValueError:
        return None
    if idx + 1 < len(steps):
        return url_for(steps[idx + 1]["route"])
    return None


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


@bp.route("/")
@login_required
def index():
    """Redirect to the first incomplete wizard step, or the dashboard.

    This is the canonical wizard entry point used by the ``setup_complete_required``
    decorator.  It reads the current setup status and forwards to either the
    first incomplete step or the dashboard when setup is already complete.

    Returns:
        A redirect response to the appropriate destination.
    """
    app = current_app._get_current_object()
    if is_setup_complete(app):
        return redirect(url_for("dashboard.index"))

    status = get_setup_status(app)
    steps = _visible_steps(status["has_remote_sources"])
    first_incomplete = next(
        (s for s in steps if not status.get(s["id"], False)),
        steps[0],
    )
    return redirect(url_for(first_incomplete["route"]))


# ---------------------------------------------------------------------------
# Explicit finish endpoint
# ---------------------------------------------------------------------------


@bp.route("/complete", methods=["POST"])
@login_required
def complete():
    """Mark setup as explicitly complete and redirect to the dashboard.

    This endpoint is called when the user clicks "Finish setup" on the final
    wizard step.  It stores that via :func:`web.setup_state.mark_setup_complete` so that
    :func:`web.setup_state.is_setup_complete` returns ``True`` on all
    subsequent requests, regardless of whether the automatic checks are all
    satisfied yet.  Without a task there is nothing to back up, so then it
    goes to the first step that is not done.

    Returns:
        A redirect response to the dashboard, or to a step of the wizard.
    """
    app = current_app._get_current_object()
    if not get_setup_status(app)["tasks"] and not is_setup_complete(app):
        flash(_("Setup is not finished yet: there is no task to back up."), "warning")
        return redirect(url_for("setup.index"))
    try:
        mark_setup_complete()
    except OSError:
        logger.exception("Cannot store that setup is finished")
        flash(_("Setup could not be saved as finished: the data folder is not writable. "
                "The server log has the details."), "danger")
        return redirect(url_for("setup.step_schedule"))
    return redirect(url_for("dashboard.index"))


# ---------------------------------------------------------------------------
# Step 1 — Stores and email
# ---------------------------------------------------------------------------


def _missing(form) -> list[str]:
    """What the first step still needs, in the words of its form."""
    empty = lambda key: not (form.get(key) or "").strip()  # noqa: E731
    texts = []
    if empty("local_path"):
        texts.append(_("Fill in the folder of the local store."))
    if empty("remote_path"):
        texts.append(_("Fill in the folder of the remote store."))
    if form.get("remote_kind") == "remote" and empty("remote_login"):
        texts.append(_("Fill in the login and the machine of the remote store."))
    return texts + general.no_addresses(form)


def _render_stores(values: dict | None = None, errors: list[str] | None = None,
                   confirm: dict | None = None):
    """The form of the first step, or the editor when the configuration cannot
    be read: that shows what is wrong with it."""
    app = current_app._get_current_object()
    _text, config, problem = general._read()
    if problem:
        return redirect(url_for("setup.step_config", line=problem["line"]))
    status = get_setup_status(app)
    if values is None:
        values = settings_form.form_values(config)
        if not config:
            values["email"] = "on"  # so that going without email is a choice
    return render_template(
        "web/wizard_stores.html",
        **_step_context(status),
        values=values,
        errors=errors or [],
        confirm=confirm,
        file_exists=_config_path().exists(),
        logins=[location["target"] for location in remote_locations(config)],
        next_url=_next_url(status, "stores") if status["stores"] else None,
    ), 422 if errors or confirm else 200


@bp.route("/stores")
@login_required
def step_stores():
    """The stores and the email addresses, as the form of the General page."""
    return _render_stores()


@bp.route("/stores", methods=["POST"])
@login_required
def save_stores():
    """Write the stores and the email addresses, checked as the General page
    does, and go on to the first step that is not done. After a setup that
    was finished before, another store is confirmed first, as there."""
    app = current_app._get_current_object()
    values = {key: request.form.get(key, "") for key in settings_form.form_values(None)}
    if missing := _missing(request.form):
        return _render_stores(values, missing)
    written, errors = general._written(request.form, settings_form.apply_setup)
    if written is None or errors:
        return _render_stores(values, errors)
    if was_finished(app) and (confirm := general._to_confirm(written)):
        return _render_stores(values, confirm=confirm)
    if not yaml.safe_load(written)["tasks"] and not is_setup_complete(app):
        try:
            mark_setup_unfinished(app)
        except OSError:
            logger.exception("Cannot store that setup starts again")
    return _write(written, "setup", _("The stores and the email addresses are saved."),
                  done="setup.index", test_next=False)


@bp.route("/stores/check", methods=["POST"])
@login_required
def check_stores():
    """The form as typed, checked, as ``general.check`` does. A form that is
    not filled in yet is no mistake: only a save says what is missing."""
    form = request.form
    errors: list[str] = []
    notes: list[dict] = []
    no_addresses = form.get("email") and not (form.get("email_sender") and form.get("email_report"))
    if not _missing(form) and not no_addresses:
        written, errors = general._written(form, settings_form.apply_setup)
        if written and not errors:
            notes = general._notes(written, was_finished(current_app._get_current_object()))
    return jsonify({"errors": errors, "notes": notes, "next_runs": []})


# ---------------------------------------------------------------------------
# Step 2 — Tasks
# ---------------------------------------------------------------------------


def _not_for_the_task_form():
    """Where to go when a task cannot be written yet: the stores come first,
    and a mistake in the configuration is put right in the editor. None when
    the form can be used."""
    app = current_app._get_current_object()
    if general._read()[2] or not get_setup_status(app)["stores"]:
        return redirect(url_for("setup.step_stores"))
    if _validate(_read_raw()):
        return redirect(url_for("setup.step_config"))
    return None


def _render_task(values: dict, old_name: str | None = None, errors: list[str] | None = None):
    status = get_setup_status(current_app._get_current_object())
    config = general._read()[1]
    return render_template(
        "web/wizard_task_form.html",
        **_step_context(status),
        values=values,
        old_name=old_name,
        errors=errors or [],
        logins=[location["target"] for location in remote_locations(config)],
        has_tasks=status["tasks"],
    ), 422 if errors else 200


@bp.route("/tasks")
@login_required
def step_tasks():
    """The tasks so far, to add another one or go on; the form of the first
    one while there is none."""
    if elsewhere := _not_for_the_task_form():
        return elsewhere
    status = get_setup_status(current_app._get_current_object())
    if not status["tasks"]:
        return _render_task(task_form.form_values(None))
    return render_template("web/wizard_tasks.html", **_step_context(status),
                           tasks=task_pages._tasks(general._read()[1]),
                           next_url=_next_url(status, "tasks"))


@bp.route("/tasks/new")
@login_required
def new_task():
    """The form for another task."""
    return _not_for_the_task_form() or _render_task(task_form.form_values(None))


@bp.route("/tasks/<name>/edit")
@login_required
def edit_task(name: str):
    """The form for a task that was added before."""
    if elsewhere := _not_for_the_task_form():
        return elsewhere
    task = task_pages._task_or_404(general._read()[1], name)
    return _render_task(task_form.form_values(task), name)


def _missing_in_task(form) -> list[str]:
    """What the task still needs, in the words of its form."""
    empty = lambda key: not (form.get(key) or "").strip()  # noqa: E731
    texts = []
    if empty("name"):
        texts.append(_("Fill in a name for the task."))
    if form.get("source_kind") == "remote" and empty("source_login"):
        texts.append(_("Fill in the login and the machine of the source."))
    if empty("source_path"):
        texts.append(_("Fill in the folder to back up."))
    return texts


@bp.route("/tasks/save", methods=["POST"])
@login_required
def save_task():
    """Write the name, the source and what to leave out of a task, checked as
    the task form does, and show the tasks."""
    if elsewhere := _not_for_the_task_form():
        return elsewhere
    form = request.form
    written, errors = None, _missing_in_task(form)
    if not errors:
        written, errors = task_pages._written(form, task_form.apply_setup)
    if written is None or errors:
        values = {key: form.get(key, "") for key in task_form.form_values(None)}
        return _render_task(values, form.get("old_name") or None, errors)
    return _write(written, "setup", _("Task '%(task)s' saved.", task=escape(form["name"].strip())),
                  done="setup.step_tasks", test_next=False)


@bp.route("/tasks/check", methods=["POST"])
@login_required
def check_task():
    """The task as typed, checked. As in the first step, only a save says what
    is missing."""
    errors: list[str] = []
    notes: list[dict] = []
    if not _missing_in_task(request.form):
        written, errors = task_pages._written(request.form, task_form.apply_setup)
        if written and not errors:
            notes = task_pages._missing_source(written, request.form["name"].strip())
    return jsonify({"errors": errors, "notes": notes, "next_runs": []})


# ---------------------------------------------------------------------------
# The configuration as YAML, instead of the first two steps
# ---------------------------------------------------------------------------

# Shown in the editor while the configuration has no task; saved only by a save
_EXAMPLE_TASK = {"name": "MyBackup", "dir_source": "/data", "excludes": ["tmp", ".cache"]}


@bp.route("/config")
@login_required
def step_config():
    """Render the configuration editor inside the wizard shell.

    The YAML editor has the saved configuration, with an example of a task
    when it has none yet, or else a whole example.  Saving is handled by the
    existing ``POST /config/`` route, which writes to disk and redirects back
    to this page via the ``next`` query parameter set in the form action.

    Returns:
        Rendered ``web/wizard_config.html`` template.
    """
    app = current_app._get_current_object()
    status = get_setup_status(app)
    file_exists = _config_path().exists()
    raw = _read_raw()
    errors = _validate(raw) if file_exists else []
    example_task = file_exists and not errors and not (yaml.safe_load(raw).get("tasks"))
    if example_task:
        raw = add_task(raw, _EXAMPLE_TASK)
    return render_template(
        "web/wizard_config.html",
        **_step_context(status),
        raw_yaml=raw,
        file_exists=file_exists,
        example_task=example_task,
        errors=errors,
        next_url=_next_url(status, "tasks") if status["tasks"] else None,
    )


# ---------------------------------------------------------------------------
# Step 3 — SSH Keys
# ---------------------------------------------------------------------------


@bp.route("/ssh-keys")
@login_required
def step_ssh_keys():
    """Render the SSH key manager inside the wizard shell.

    Generating and deleting keys is handled by the existing SSH key routes,
    which redirect back here after each action so the stepper stays visible.
    If the config has no remote sources this step is skipped automatically.

    Returns:
        Rendered ``web/wizard_ssh_keys.html`` template, or a redirect to the
        connections step if no remote sources are configured.
    """
    app = current_app._get_current_object()
    status = get_setup_status(app)

    if not status["has_remote_sources"]:
        return redirect(url_for("setup.step_schedule"))

    ctx = _step_context(status)
    ctx["keys"] = _list_keys()
    ctx["store"] = remote_store()
    ctx["known_hosts"] = _config_hosts()
    ctx["next_url"] = _next_url(status, "ssh_key")
    return render_template("web/wizard_ssh_keys.html", **ctx)


# ---------------------------------------------------------------------------
# Step 4 — Connections
# ---------------------------------------------------------------------------


@bp.route("/connections")
@login_required
def step_connections():
    """Render the connection tester inside the wizard shell.

    SSH and email tests call the same JSON endpoints as the standalone
    connections page.  A successful test records the result via
    :func:`web.setup_state.mark_connection_tested` and the step badge
    updates on the next page load.  If the config has no remote sources
    this step is skipped automatically.

    Returns:
        Rendered ``web/wizard_connections.html`` template, or a redirect to
        the schedule step if no remote sources are configured.
    """
    app = current_app._get_current_object()
    status = get_setup_status(app)

    if not status["has_remote_sources"]:
        return redirect(url_for("setup.step_schedule"))

    ctx = _step_context(status)
    ctx["next_url"] = _next_url(status, "connection")
    ctx["remote_hosts"] = _parse_remote_hosts()
    # Per host the public key to install, so the template can offer it
    # without the user having to navigate away: a key tied to the host, else
    # the first key for every host
    keys = _list_keys()
    for rh in ctx["remote_hosts"]:
        key = next((k for k in keys if rh["host"] in k["hosts"]), None) \
            or next((k for k in keys if not k["hosts"]), None)
        rh["key_name"] = key["name"] if key else None
        rh["public_key"] = key["public_key"] if key else None
    # Pre-fill the email test field with the report recipient from config.
    try:
        config_path = _config_path()
        if config_path.exists():
            parsed = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            ctx["email_report"] = parsed.get("email_report", "")
        else:
            ctx["email_report"] = ""
    except Exception:
        ctx["email_report"] = ""
    ctx["mail_server"] = server_label(app)
    ctx.update(notifications(app))
    # Without addresses in the configuration no email is sent: nothing to test
    config = read_config(app)
    ctx["email_off"] = bool(config) and email_addresses(config) is None
    return render_template("web/wizard_connections.html", **ctx)


# ---------------------------------------------------------------------------
# Step 5 — Schedule
# ---------------------------------------------------------------------------


@bp.route("/schedule")
@login_required
def step_schedule():
    """Render the schedule configuration page inside the wizard shell.

    Schedule save and remove actions are handled by the existing schedule
    routes, which redirect back here.  When all checks pass automatically
    the "Finish setup" button is shown as a primary CTA alongside the
    manual finish form.

    Returns:
        Rendered ``web/wizard_schedule.html`` template.
    """
    app = current_app._get_current_object()
    status = get_setup_status(app)
    ctx = _step_context(status)
    ctx["cfg"] = load_schedule(app)
    ctx["job_status"] = get_job_status(app)
    # all_checks_pass tells the template whether to show the auto-complete
    # banner vs the manual "Finish setup" button.
    all_checks = (
        status["config"]
        and status["tasks"]
        and status["ssh_key"]
        and status["connection"]
        and status["schedule"]
    )
    ctx["all_checks_pass"] = all_checks
    return render_template("web/wizard_schedule.html", **ctx)
