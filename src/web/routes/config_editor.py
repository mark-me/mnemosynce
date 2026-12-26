"""YAML configuration editor routes."""

import logging
import re
from pathlib import Path

import yaml
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from markupsafe import escape

from backup_server.config_file import (
    REQUIRED_KEYS,
    bandwidth_limit_errors,
    email_address_errors,
    email_errors,
    monthly_check_errors,
    store_warning_errors,
    task_errors,
)
from backup_server.dumps import dump_command, dump_errors, is_dump_settings
from web import config_history as history
from web.auth import login_required
from web.clock import show_unix
from web.i18n import _
from web.messages import stored
from web.redirects import next_url
from web.scheduler import refresh_jobs
from web.setup_state import is_setup_complete

logger = logging.getLogger(__name__)
bp = Blueprint("config_editor", __name__, url_prefix="/config")
_SESSION_KEY = "config_draft"


def _config_path():
    """Return the filesystem path to the active backup configuration file.

    This reads the CONFIG_PATH setting from the current Flask application
    so helper functions and routes can load or overwrite the YAML config.

    Returns:
        The Path-like object configured as CONFIG_PATH on the Flask app.
    """
    return current_app.config["CONFIG_PATH"]


def _read_raw() -> str:
    """Read the current raw YAML configuration text from disk or a template.

    This returns the saved config file contents when it exists, or a
    starter template string when no configuration has been created yet.

    Returns:
        str: The raw YAML configuration text to display in the editor.
    """
    path = _config_path()
    return path.read_text(encoding="utf-8") if path.exists() else _empty_template()


def _empty_template() -> str:
    """Return the default starter YAML template for a new backup configuration.

    This template provides sensible placeholder values and structure for
    local and remote backup directories, email settings, and an example task.

    Returns:
        str: A multi-line YAML string used to seed a new configuration file.
    """
    return """\
# Mnemosynce configuration
dir_backup_local: /mnt/backup/local
dir_backup_remote: user@backup-host:/mnt/backup/remote
# Who the reports are from and go to; leave out both to get no email
email_sender: your.account@gmail.com
email_report: you@example.com
# email_admin: admin@example.com
tasks:
  - name: MyBackup
    dir_source: /data
    excludes:
      - tmp
      - .cache
    # A database? Back up a dump, made right before the backup copies:
    # before_backup:
    #   postgres:
    #     container: app-db
    #     database: app
"""


_REMOTE_RE = re.compile(r"^[^@]+@[^:]+:.+$")


def _extract_remote_hosts(parsed: dict) -> set[str]:
    """Return a set of 'user@host' strings from all remote locations in config.

    Covers both ``dir_backup_remote`` and any remote ``dir_source`` in tasks.
    Used to detect whether a save has changed which hosts need to be reachable.
    """
    hosts: set[str] = set()
    for field in ("dir_backup_remote",):
        value = str(parsed.get(field, ""))
        m = re.match(r"^([^@]+@[^:/]+):", value)
        if m:
            hosts.add(m.group(1))
    for task in parsed.get("tasks") or []:
        if not isinstance(task, dict):
            continue
        source = str(task.get("dir_source", ""))
        m = re.match(r"^([^@]+@[^:/]+):", source)
        if m:
            hosts.add(m.group(1))
    return hosts


def _check_local_paths(parsed: dict) -> list[str]:
    """Return non-blocking warnings for local paths that do not exist on disk.

    Only local (non-SSH) paths are checked — remote ``user@host:/path``
    sources cannot be tested from this process.  The warnings are advisory:
    the config is still saved so the user does not lose their work.

    Args:
        parsed (dict): The already-validated YAML config as a Python dict.

    Returns:
        list[str]: Warning strings for each missing local path, possibly empty.
    """
    warnings: list[str] = []
    for field in ("dir_backup_local", "dir_backup_remote"):
        value = parsed.get(field, "")
        if value and not _REMOTE_RE.match(str(value)):
            if not Path(str(value)).is_dir():
                warnings.append(
                    _('Folder not found: "%(path)s" (%(field)s). Check the path, and in Docker '
                      'that the folder is mounted in the container.',
                      path=value, field=field)
                )
    for task in parsed.get("tasks") or []:
        if not isinstance(task, dict):
            continue
        source = str(task.get("dir_source", ""))
        if source and not _REMOTE_RE.match(source):
            if not Path(source).is_dir():
                warnings.append(
                    _('Folder not found: "%(path)s" (task "%(task)s"). Check the path, and in '
                      'Docker that the folder is mounted in the container.',
                      path=source, task=task.get("name", "?"))
                )
    return warnings


def _validate(raw_yaml: str) -> list:
    """Validate raw YAML configuration text and return any human-readable errors.

    This checks that the YAML parses, has the expected top-level structure
    and required keys, and that each task entry is shaped correctly.

    Args:
        raw_yaml (str): The raw YAML configuration text submitted by the user.

    Returns:
        list: A list of error message strings; empty when the configuration is valid.
    """
    errors = []
    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return [_syntax_error(exc)]
    if not isinstance(parsed, dict):
        return [_("The configuration must be made of settings, each written as name: value.")]
    missing = [k for k in REQUIRED_KEYS if k not in parsed]
    if missing:
        errors.append(_("These settings are missing: %(keys)s", keys=", ".join(missing)))
    for check in (email_address_errors, email_errors, store_warning_errors,
                  monthly_check_errors):
        errors.extend(stored(error) for error in check(parsed))
    errors.extend(stored(error) for error in bandwidth_limit_errors({**parsed, "tasks": []}))
    errors.extend(_schedule_errors(parsed.get("schedule"), _("The global schedule")))
    tasks = parsed.get("tasks")
    if isinstance(tasks, list):
        names = [t.get("name") for t in tasks if isinstance(t, dict)]
        duplicates = sorted({str(n) for n in names if n is not None and names.count(n) > 1})
        if duplicates:
            errors.append(_("Each task needs a name of its own; used more than once: %(names)s.",
                            names=", ".join(duplicates)))
        for i, task in enumerate(tasks):
            if not isinstance(task, dict):
                errors.append(_("Task %(number)s must be made of settings, each written as "
                                "name: value.", number=i + 1))
                continue
            for key in ("name", "dir_source"):
                if key not in task:
                    name = task.get("name", f"#{i + 1}")
                    errors.append(_("Task '%(task)s' lacks the setting '%(key)s'.",
                                    task=name, key=key))
            errors.extend(stored(error) for error in
                          task_errors(parsed, task))
            if "schedule" in task:
                errors.extend(_schedule_errors(
                    task["schedule"], _("Task '%(task)s': its schedule",
                                        task=task.get("name", f"#{i + 1}"))))
    elif tasks is not None:
        errors.append(_("'tasks' must be a list, in which each task starts with a dash (-)."))
    return errors


def _syntax_error(exc: yaml.YAMLError) -> str:
    """Where the YAML does not parse, in words of our own: the parser's text
    goes to the log, not into a page or an answer."""
    logger.debug("YAML refused: %s", exc)
    mark = getattr(exc, "problem_mark", None)
    if mark is None:
        return _("YAML syntax error: the text is not valid YAML.")
    return _("YAML syntax error on line %(line)s, column %(column)s: check the indentation, "
             "a missing colon, or a quote that is not closed.",
             line=int(mark.line) + 1, column=int(mark.column) + 1)


def _schedule_errors(schedule, what: str) -> list[str]:
    """Check a ``schedule``: a mapping with a cron expression the scheduler
    can use, and ``enabled`` true or false: without it a schedule does not run
    (``backup_server.config_file.schedule_on``). ``what`` names it in the
    message."""
    from web.scheduler import cron_trigger

    if schedule is None:
        return []
    if not isinstance(schedule, dict) or "cron" not in schedule:
        return [_('%(what)s needs a cron expression, such as cron: "0 3 * * *".', what=what)]
    cron = str(schedule["cron"])
    if len(cron.split()) != 5:
        return [_("%(what)s: the cron expression '%(cron)s' needs exactly 5 fields: "
                  "minute hour day month weekday.", what=what, cron=cron)]
    try:
        cron_trigger(cron)
    except Exception as exc:
        logger.debug("Cron expression %r refused: %s", cron, exc)
        return [_("%(what)s: the cron expression '%(cron)s' is not valid: each field takes a "
                  "number in its range, a list, a range or *: minute 0-59, hour 0-23, "
                  "day 1-31, month 1-12, weekday 0-6.", what=what, cron=cron)]
    if not isinstance(schedule.get("enabled"), bool):
        return [_("%(what)s needs enabled: true to run, or enabled: false to keep it "
                  "without running.", what=what)]
    return []


def _dump_commands(raw_yaml: str) -> list[dict]:
    """The commands written from the dump settings of the tasks in *raw_yaml*,
    for the editor to show what will run: ``{"task", "command"}`` per task
    whose settings are valid. Empty when the YAML does not parse."""
    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError:
        return []
    tasks = parsed.get("tasks") if isinstance(parsed, dict) else None
    commands = []
    for task in tasks if isinstance(tasks, list) else []:
        if (isinstance(task, dict) and is_dump_settings(task.get("before_backup"))
                and isinstance(task.get("dir_source"), str) and not dump_errors(task)):
            commands.append({"task": task.get("name", "?"), "command": dump_command(task)})
    return commands


@bp.route("/", methods=["GET"])
@login_required
def editor():
    """Render the YAML configuration editor with the current or template config.

    This clears any in-progress draft from the session and displays the
    saved configuration file if it exists, or a starter template otherwise.
    """
    session.pop(_SESSION_KEY, None)
    raw = _read_raw()
    return render_template(
        "web/config_editor.html",
        raw_yaml=raw,
        file_exists=_config_path().exists(),
        errors=[],
        dump_commands=_dump_commands(raw),
    )


@bp.route("/", methods=["POST"])
@login_required
def save():
    """Validate and persist posted YAML configuration from the editor form.

    This runs structural checks on the submitted YAML, redisplaying the
    editor with error messages when validation fails, or writes the new
    configuration to disk and redirects back to the editor on success.

    Returns:
        A rendered editor template with validation errors and 422 status
        for invalid input, or a redirect response after a successful save.
    """
    raw = request.form.get("raw_yaml", "")
    if errors := _validate(raw):
        session[_SESSION_KEY] = raw
        for error in errors:
            flash(escape(error), "danger")
        return render_template(
            "web/config_editor.html",
            raw_yaml=raw,
            file_exists=_config_path().exists(),
            errors=errors,
            dump_commands=_dump_commands(raw),
        ), 422

    source = "setup" if request.args.get("next", "").startswith("setup.") else "editor"
    return _write(raw, source)


def _write(raw: str, source: str, saved: str | None = None, done: str | None = None,
           test_next: bool = True):
    """Write a configuration that passed the checks, keep it in the history,
    register the backup jobs again, and go on: to the connection tests when
    the remote hosts changed, otherwise to the endpoint ``done``, or back to
    the editor or the page ``next`` names. ``saved`` is what it says then: a
    flash message, which is shown unescaped. Without ``test_next`` the setup
    wizard goes to ``done`` for changed hosts too, as it tests them later."""
    # Snapshot remote hosts from the current config before overwriting it,
    # so we can detect whether the save changes which hosts need to be reached.
    old_hosts: set[str] = set()
    config_path = _config_path()
    if config_path.exists():
        try:
            old_parsed = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            if isinstance(old_parsed, dict):
                old_hosts = _extract_remote_hosts(old_parsed)
        except Exception:
            pass

    history.write_config(config_path, raw, source)
    session.pop(_SESSION_KEY, None)
    refresh_jobs(current_app._get_current_object())

    new_parsed = yaml.safe_load(raw)
    new_hosts = _extract_remote_hosts(new_parsed) if isinstance(new_parsed, dict) else set()
    hosts_changed = new_hosts != old_hosts

    path_warnings = _check_local_paths(new_parsed) if isinstance(new_parsed, dict) else []
    if path_warnings:
        for w in path_warnings:
            flash(escape(w), "warning")

    complete = is_setup_complete(current_app)
    if hosts_changed and (complete or test_next):
        # Remote hosts changed — the new hosts count as untested (see
        # setup_state), so go to the connection tests with a nudge: the
        # wizard's step during setup, the connections page once it is finished.
        flash(_("Configuration saved. It names other machines than before: test the "
                "connections below again."), "warning")
        if complete:
            return redirect(url_for("connections.index"))
        return redirect(url_for("setup.step_connections"))

    flash(saved or _("Configuration saved successfully."), "success")
    return redirect(url_for(done) if done else next_url("config_editor.editor"))


@bp.route("/reset", methods=["POST"])
@login_required
def reset():
    """Discard any unsaved configuration draft and reload the saved config.

    This clears the draft YAML from the session, shows an informational
    flash message, and redirects back to the editor view.
    """
    session.pop(_SESSION_KEY, None)
    flash(_("Your changes are discarded: this is the saved version again."), "info")
    return redirect(url_for("config_editor.editor"))


# ----------------------------------------------------------------------------
# The history of the configuration
# ----------------------------------------------------------------------------

@bp.route("/history/")
@login_required
def history_list():
    """Every version of the configuration, newest first, each with its change
    against the version before."""
    config = _config_path()
    history.keep_outside_change(config)
    found = history.versions(config)
    texts = {v["id"]: history.read_version(config, v["id"]) or "" for v in found}
    for index, version in enumerate(found):
        before = found[index + 1]["id"] if index + 1 < len(found) else None
        version["shown"] = show_unix(version["time"], seconds=True)
        version["change"] = history.change(texts[before] if before else "", texts[version["id"]])
        version["first"] = before is None
    return render_template("web/config_history.html", versions=found,
                           current=found[0]["id"] if found else None)


def _version_or_404(version_id: str) -> str:
    text = history.read_version(_config_path(), version_id)
    if text is None:
        abort(404)
    return text


@bp.route("/history/<version_id>")
@login_required
def history_version(version_id: str):
    """A version: what putting it back changes in the configuration as it is
    now, and whether it still passes the checks."""
    text = _version_or_404(version_id)
    config = _config_path()
    now = config.read_text(encoding="utf-8") if config.exists() else ""
    version = next(v for v in history.versions(config) if v["id"] == version_id)
    version["shown"] = show_unix(version["time"], seconds=True)
    return render_template("web/config_version.html", version=version, raw_yaml=text,
                           change=history.change(now, text), errors=_validate(text))


@bp.route("/history/<version_id>/restore", methods=["POST"])
@login_required
def history_restore(version_id: str):
    """Put a version back: a save like any other, checked first."""
    text = _version_or_404(version_id)
    if errors := _validate(text):
        for error in errors:
            flash(escape(error), "danger")
        return redirect(url_for("config_editor.history_version", version_id=version_id))
    return _write(text, "restore", _("The earlier version is put back."),
                  done="config_editor.history_list")


@bp.route("/history/<version_id>/open")
@login_required
def history_open(version_id: str):
    """A version in the editor, to fix one that no longer passes the checks;
    nothing is written until it is saved."""
    text = _version_or_404(version_id)
    return render_template("web/config_editor.html", raw_yaml=text,
                           file_exists=_config_path().exists(), errors=_validate(text),
                           dump_commands=_dump_commands(text))
