"""Checking and saving the configuration, for every page that changes it.

The editor, the General page, the task form, the setup wizard and a version that is put back all
save through here: refused for the same reasons, kept in the history, with the jobs registered
again and the same next page. ``web.config_file`` reads the file, and ``web.config_history``
writes it and keeps the versions.
"""

import logging
from pathlib import Path

from flask import current_app, flash, redirect, url_for
from markupsafe import escape

from backup_server.config_file import (
    REQUIRED_KEYS,
    bandwidth_limit_errors,
    email_address_errors,
    email_errors,
    language_errors,
    monthly_check_errors,
    retention_errors,
    store_warning_errors,
    task_errors,
)
from backup_server.remote import remote
from web import config_history as history
from web import settings_copy
from web.config_file import ConfigFile, NoSettings, parse, problem_text, read_config, read_file
from web.i18n import _
from web.messages import stored
from web.redirects import next_url
from web.scheduler import cron_trigger, refresh_jobs
from web.setup_state import is_setup_complete, remote_hosts

logger = logging.getLogger(__name__)

def config_errors(raw_yaml: str) -> list[str]:
    """Validate raw YAML configuration text and return any human-readable errors.

    This checks that the YAML parses, has the expected top-level structure
    and required keys, and that each task entry is shaped correctly.

    Args:
        raw_yaml (str): The raw YAML configuration text submitted by the user.

    Returns:
        list: A list of error message strings; empty when the configuration is valid.
    """
    errors = []
    parsed, error = parse(raw_yaml)
    if not parsed:
        return [problem_text(error or NoSettings())]
    missing = [k for k in REQUIRED_KEYS if k not in parsed]
    if missing:
        errors.append(_("These settings are missing: %(keys)s", keys=", ".join(missing)))
    for check in (email_address_errors, email_errors, language_errors,
                  store_warning_errors, monthly_check_errors):
        errors.extend(stored(error) for error in check(parsed))
    for check in (bandwidth_limit_errors, retention_errors):   # those of the tasks are below
        errors.extend(stored(error) for error in check({**parsed, "tasks": []}))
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


def _schedule_errors(schedule, what: str) -> list[str]:
    """Check a ``schedule``: a mapping with a cron expression the scheduler
    can use, and ``enabled`` true or false: without it a schedule does not run
    (``backup_server.config_file.schedule_on``). ``what`` names it in the
    message."""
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


def file_errors(file: ConfigFile) -> list[str]:
    """What is wrong with the file as it is; nothing while there is none."""
    if not file.readable:
        return [file.problem]
    return config_errors(file.text) if file.exists else []


def why_not_saved(raw: str) -> list[str]:
    """What keeps *raw* from being saved: what is wrong with it, or a file that cannot be read,
    which a save would replace while nobody has seen it."""
    now = read_file(current_app)
    return config_errors(raw) or ([] if now.readable else [now.problem])


def missing_folders(parsed: dict) -> list[str]:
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
        if value and not remote(str(value)):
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
        if source and not remote(source):
            if not Path(source).is_dir():
                warnings.append(
                    _('Folder not found: "%(path)s" (task "%(task)s"). Check the path, and in '
                      'Docker that the folder is mounted in the container.',
                      path=source, task=task.get("name", "?"))
                )
    return warnings


def save_config(raw: str, source: str, saved: str | None = None, done: str | None = None,
                test_next: bool = True):
    """Write a configuration that passed the checks, keep it in the history,
    register the backup jobs again, and go on: to the connection tests when
    the remote hosts changed, otherwise to the endpoint ``done``, or back to
    the editor or the page ``next`` names. ``saved`` is what it says then: a
    flash message, which is shown unescaped. Without ``test_next`` the setup
    wizard goes to ``done`` for changed hosts too, as it tests them later."""
    # Snapshot remote hosts from the current config before overwriting it,
    # so we can detect whether the save changes which hosts need to be reached.
    old_hosts = remote_hosts(read_config(current_app))

    history.write_config(current_app.config["CONFIG_PATH"], raw, source)
    refresh_jobs(current_app._get_current_object())
    settings_copy.after_change(current_app._get_current_object())

    new_parsed = parse(raw)[0]
    hosts_changed = remote_hosts(new_parsed) != old_hosts

    path_warnings = missing_folders(new_parsed)
    if path_warnings:
        for w in path_warnings:
            flash(escape(w), "warning")

    complete = is_setup_complete(current_app)
    if hosts_changed and (complete or test_next):
        # Remote hosts changed — the new hosts count as untested (see
        # setup_state), so go to the connection tests with a nudge: the
        # wizard's step during setup, the Machines page once it is finished.
        flash(_("Configuration saved. It names other machines than before: test the "
                "connections below again."), "warning")
        if complete:
            return redirect(url_for("machines.index"))
        return redirect(url_for("setup.step_machines"))

    flash(saved or _("Configuration saved successfully."), "success")
    return redirect(url_for(done) if done else next_url("config_editor.editor"))
