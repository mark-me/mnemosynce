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
from backup_server.remote import remote
from web import settings_form, task_form
from web.auth import login_required
from web.config_file import parse, read_config, read_file, tasks_of
from web.config_forms import (
    editor_text,
    missing_source,
    no_addresses,
    settings_notes,
    store_to_confirm,
    task_or_404,
    written_settings,
    written_task,
)
from web.config_save import file_errors, save_config
from web.config_text import add_task
from web.found_in_source import look_in
from web.i18n import N_, _
from web.mail import server_label
from web.redirects import next_endpoint
from web.routes.connections import notifications
from web.scheduler import get_job_status, load_schedule
from web.setup_state import (
    connection_targets,
    get_setup_status,
    is_setup_complete,
    mark_setup_complete,
    mark_setup_unfinished,
    remote_locations,
    tested_hosts,
    was_finished,
)
from web.ssh_keys import config_hosts, list_keys, remote_store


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


def _step_context(status: dict, here: str) -> dict:
    """Build the template context shared by all wizard step pages.

    Args:
        status (dict): Output of :func:`web.setup_state.get_setup_status`.
        here (str): The ``id`` of the step the page belongs to.

    Returns:
        dict: Template variables for the stepper header and step navigation. Each step says
        whether it is ``done`` and whether it is the one on the page, ``here``.
    """
    return {
        "wizard_steps": [
            {**step, "done": bool(status.get(step["id"])), "here": step["id"] == here}
            for step in _visible_steps(status["has_remote_sources"])],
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
    return texts + no_addresses(form)


def _render_stores(values: dict | None = None, errors: list[str] | None = None,
                   confirm: dict | None = None):
    """The form of the first step, or the editor when the configuration cannot
    be read: that shows what is wrong with it."""
    app = current_app._get_current_object()
    file = read_file(app)
    config = file.settings
    if file.error:
        return redirect(url_for("setup.step_config", line=file.line))
    status = get_setup_status(app)
    if values is None:
        values = settings_form.form_values(config)
        if not config:
            values["email"] = "on"  # so that going without email is a choice
    return render_template(
        "web/wizard_stores.html",
        **_step_context(status, "stores"),
        values=values,
        errors=errors or [],
        confirm=confirm,
        file_exists=file.exists,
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
    written, errors = written_settings(request.form, settings_form.apply_setup)
    if written is None or errors:
        return _render_stores(values, errors)
    if was_finished(app) and (confirm := store_to_confirm(written)):
        return _render_stores(values, confirm=confirm)
    if not parse(written)[0]["tasks"] and not is_setup_complete(app):
        try:
            mark_setup_unfinished(app)
        except OSError:
            logger.exception("Cannot store that setup starts again")
    return save_config(written, "setup", _("The stores and the email addresses are saved."),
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
        written, errors = written_settings(form, settings_form.apply_setup)
        if written and not errors:
            notes = settings_notes(written, was_finished(current_app._get_current_object()))
    return jsonify({"errors": errors, "notes": notes, "next_runs": []})


# ---------------------------------------------------------------------------
# Step 2 — Tasks
# ---------------------------------------------------------------------------


def _not_for_the_task_form():
    """Where to go when a task cannot be written yet: the stores come first,
    and a mistake in the configuration is put right in the editor. None when
    the form can be used."""
    app = current_app._get_current_object()
    file = read_file(app)
    if file.error or not get_setup_status(app)["stores"]:
        return redirect(url_for("setup.step_stores"))
    if file_errors(file):
        return redirect(url_for("setup.step_config"))
    return None


def _render_task(values: dict, old_name: str | None = None, errors: list[str] | None = None):
    status = get_setup_status(current_app._get_current_object())
    config = read_config(current_app)
    return render_template(
        "web/wizard_task_form.html",
        **_step_context(status, "tasks"),
        values=values,
        old_name=old_name,
        errors=errors or [],
        logins=[location["target"] for location in remote_locations(config)],
        has_tasks=status["tasks"],
        # The Connections step opens the form of a task too, and gets the user back
        back=next_endpoint("setup.step_tasks" if status["tasks"] else "setup.step_stores"),
        **task_form.before_context(values),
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
    return render_template("web/wizard_tasks.html", **_step_context(status, "tasks"),
                           tasks=tasks_of(read_config(current_app)),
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
    task = task_or_404(read_config(current_app), name)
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
    """Write what the step asks of a task, checked as the task form does, and
    show the tasks, or the Connections step with ``?next=``."""
    if elsewhere := _not_for_the_task_form():
        return elsewhere
    form = request.form
    written, errors = None, _missing_in_task(form)
    if not errors:
        written, errors = written_task(form, task_form.apply_setup)
    if written is None or errors:
        return _render_task(task_form.typed_values(form), form.get("old_name") or None, errors)
    return save_config(written, "setup",
                       _("Task '%(task)s' saved.", task=escape(form["name"].strip())),
                       done=next_endpoint("setup.step_tasks"), test_next=False)


@bp.route("/tasks/check", methods=["POST"])
@login_required
def check_task():
    """The task as typed, checked. As in the first step, only a save says what
    is missing."""
    errors: list[str] = []
    notes: list[dict] = []
    if not _missing_in_task(request.form):
        written, errors = written_task(request.form, task_form.apply_setup)
        if written and not errors:
            notes = missing_source(written, request.form["name"].strip())
    return jsonify({"errors": errors, "notes": notes, "next_runs": []})


def _found_in(task: dict) -> dict | None:
    """The databases and apps in the source of a task, as ``look_in`` gives them; None when
    there is nothing to say. A machine is looked at once its connection test passed: before
    that it cannot be read, or its key is not trusted yet."""
    there = remote((task.get("dir_source") or "").strip())
    if there and there.login not in tested_hosts(current_app):
        return None
    found = look_in(task)
    return None if found is None or found["nothing"] else found


@bp.route("/tasks/look", methods=["POST"])
@login_required
def look_in_task():
    """The databases and apps in the source of the task as typed, or null."""
    values = task_form.task_values(request.form)
    return jsonify(_found_in({name: value for name, value in values.items()
                              if value is not None}))


@bp.route("/tasks/<name>/look", methods=["POST"])
@login_required
def look_in_saved_task(name: str):
    """The same for a task in the configuration, for the Connections step."""
    return jsonify(_found_in(task_or_404(read_config(current_app), name)))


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
    file = read_file(current_app)
    raw, errors = editor_text(file), file_errors(file)
    example_task = file.exists and not errors and not file.settings.get("tasks")
    if example_task:
        raw = add_task(raw, _EXAMPLE_TASK)
    return _render_editor(raw, errors, example_task=example_task)


def refused_config(raw: str, errors: list[str]):
    """The editor in the wizard with *raw*, which was not saved, and why not."""
    return _render_editor(raw, errors, refused=True), 422


def _render_editor(raw: str, errors: list[str], example_task: bool = False,
                   refused: bool = False):
    app = current_app._get_current_object()
    status = get_setup_status(app)
    file = read_file(app)
    return render_template(
        "web/wizard_config.html",
        # The YAML in place of the forms of the first two steps
        **_step_context(status, "tasks" if status["stores"] else "stores"),
        raw_yaml=raw,
        file_exists=file.exists,
        example_task=example_task,
        errors=errors,
        # The forms of the first steps need a file they can use, whatever was typed here
        back_to_forms=not file_errors(file),
        next_url=_next_url(status, "tasks") if status["tasks"] and not refused else None,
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

    ctx = _step_context(status, "ssh_key")
    ctx["keys"] = list_keys()
    ctx["store"] = remote_store()
    ctx["known_hosts"] = config_hosts()
    ctx["next_url"] = _next_url(status, "ssh_key")
    return render_template("web/wizard_ssh_keys.html", **ctx)


# ---------------------------------------------------------------------------
# Step 4 — Connections
# ---------------------------------------------------------------------------


def _tasks_on(login: str, config: dict) -> list[dict]:
    """The tasks with their source on a machine, each with where to look in it and its form."""
    return [{"name": task["name"],
             "look": url_for("setup.look_in_saved_task", name=task["name"]),
             "edit": url_for("setup.edit_task", name=task["name"],
                             next="setup.step_connections")}
            for task in tasks_of(config)
            if (there := remote(str(task.get("dir_source") or "").strip()))
            and there.login == login and task.get("name")]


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

    ctx = _step_context(status, "connection")
    ctx["next_url"] = _next_url(status, "connection")
    ctx["remote_hosts"] = _parse_remote_hosts()
    # Per host the public key to install, so the template can offer it
    # without the user having to navigate away: a key tied to the host, else
    # the first key for every host
    keys = list_keys()
    for rh in ctx["remote_hosts"]:
        key = next((k for k in keys if rh["host"] in k["hosts"]), None) \
            or next((k for k in keys if not k["hosts"]), None)
        rh["key_name"] = key["name"] if key else None
        rh["public_key"] = key["public_key"] if key else None
    # Pre-fill the email test field with the report recipient from config.
    config = read_file(app).settings
    for rh in ctx["remote_hosts"]:
        rh["tasks"] = _tasks_on(rh["target"], config)
    ctx["email_report"] = config.get("email_report", "")
    ctx["mail_server"] = server_label(app)
    ctx.update(notifications(app))
    # Without addresses in the configuration no email is sent: nothing to test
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
    ctx = _step_context(status, "schedule")
    ctx["cfg"] = load_schedule(app)
    # The next run of the tasks that follow this schedule, for the status card
    ctx["next_run"] = next((task["next_run_display"] for task in get_job_status(app)["tasks"]
                            if task["follows"] == "global" and task["next_run_iso"]), None)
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
