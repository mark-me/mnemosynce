"""What the forms do that change the configuration, on their own page and in the setup wizard.

``web.settings_form`` and ``web.task_form`` turn a form into settings and write those into a text.
Here is what comes around that: the configuration as it would be written, whether it passes the
checks (``web.config_save``), and what the form says about it before it is saved.
"""

import logging

from flask import abort, current_app, request, url_for

from web import config_history as history
from web import keeping_less, settings_form, task_form
from web.config_file import ConfigFile, parse, read_config, read_file, task_named
from web.config_save import config_errors, missing_folders
from web.config_text import TaskNotFound, split_location
from web.i18n import _
from web.ssh_keys import is_trusted

logger = logging.getLogger(__name__)

# ----------------------------------------------------------------------------
# The general settings
# ----------------------------------------------------------------------------

def no_addresses(form) -> list[str]:
    """What to say when email is on without any address."""
    if not form.get("email") or any((form.get(key) or "").strip()
                                    for key in ("email_sender", "email_report")):
        return []
    return [_("Fill in who the emails are from and who gets the reports, or switch email off.")]


def no_summary_time(form) -> list[str]:
    """What to say when a weekly summary is chosen without its time."""
    if form.get("email_when") != "weekly" or form.get("email_summary_time", "08:00").strip():
        return []
    return [_("Fill in the time of the weekly summary.")]


def written_settings(form, apply=settings_form.apply) -> tuple[str | None, list[str]]:
    """The configuration with the posted settings in it, and the errors of
    the editor's checks; no text when it cannot be written at all. ``apply``
    writes them: ``settings_form.apply_setup`` for the setup wizard."""
    file = read_file(current_app)
    if file.error:
        return None, [file.problem]
    values = settings_form.settings_values(form, file.settings)
    if errors := no_addresses(form) + no_summary_time(form):
        return None, errors
    try:
        written = apply(file.text, values)
    except ValueError as exc:
        logger.warning("Cannot write the general settings into the configuration: %s", exc)
        return None, [_("The settings cannot be written into the configuration as it is. "
                        "Change them in the configuration editor.")]
    return written, config_errors(written)


def _changed_stores(written: str) -> list[str]:
    """What happens to the snapshots, for each store that is another one in
    the configuration as it would be written."""
    before, after = read_config(current_app), parse(written)[0]
    texts = []
    for key in ("dir_backup_local", "dir_backup_remote"):
        old, new = (str(config.get(key) or "") for config in (before, after))
        if not old or old.rstrip("/") == new.rstrip("/"):
            continue
        texts.append(_(
            "The snapshots stay in %(old)s: they are not moved, and Mnemosynce no longer shows "
            "or cleans them up. The next backup starts from nothing in %(new)s and copies every "
            "file again.", old=old, new=new) if key == "dir_backup_local" else _(
            "The second copies stay in %(old)s: they are not moved, and no longer cleaned up. The "
            "next backup sends every snapshot of the local store to %(new)s, which can take long.",
            old=old, new=new))
    return texts


def settings_notes(written: str, in_use: bool = True) -> list[dict]:
    """What the form says about the settings as typed besides the errors, as
    the task form does (``routes.tasks._notes``). Not in use yet, the stores have no
    snapshots to say anything about, and the setup wizard has a step of its
    own to test the machines."""
    config = parse(written)[0]
    notes = _changed_stores(written) if in_use else []
    notes += missing_folders({**config, "tasks": []})
    hosts = untrusted_host_notes(config.get("dir_backup_remote")) if in_use else []
    return [{"text": text} for text in notes] + hosts


# ----------------------------------------------------------------------------
# A task
# ----------------------------------------------------------------------------

def task_or_404(parsed: dict, name: str) -> dict:
    task = task_named(parsed, name)
    if task is None:
        abort(404)
    return task


def global_schedule(parsed: dict) -> dict | None:
    schedule = parsed.get("schedule")
    return schedule if isinstance(schedule, dict) and schedule.get("cron") else None


def written_task(form, apply=task_form.apply) -> tuple[str | None, list[str]]:
    """The configuration with the posted task in it, and the errors of the
    editor's checks; no text when it cannot be written at all. ``apply``
    writes it: ``task_form.apply_setup`` for the setup wizard."""
    file = read_file(current_app)
    parsed = file.settings
    old_name = form.get("old_name") or None
    current = task_or_404(parsed, old_name) if old_name else None
    glob = global_schedule(parsed)
    values = task_form.task_values(form, current, glob.get("cron") if glob else None)
    try:
        if not file.readable:
            raise file.error
        written = apply(file.text, old_name, values)
    except TaskNotFound:
        return None, [_("There is no task '%(task)s' in the configuration any more.",
                        task=old_name)]
    except Exception as exc:  # no list of tasks, or a file that is not YAML
        logger.warning("Cannot write a task into the configuration: %s", exc)
        return None, [_("The task cannot be written into the configuration as it is. "
                        "Open the configuration editor to fix the file.")]
    return written, config_errors(written)


def missing_source(written: str, name: str) -> list[dict]:
    """The editor's warning for the task's local folder, when it is not
    there: checked on the configuration as it would be written, as a save in
    the editor checks it."""
    task = task_named(parse(written)[0], name)
    return [{"text": w} for w in missing_folders({"tasks": [task]})] if task else []


def untrusted_host_notes(location) -> list[dict]:
    """The note for a folder on another machine, ``user@host:/path``, whose
    host key is not trusted yet; none for a folder on this server."""
    kind, login, _path = split_location(location)
    host = login.rsplit("@", 1)[1] if kind == "remote" else ""
    if not host or is_trusted(host):
        return []
    return [{"text": _("Mnemosynce has no trusted host key for %(host)s yet: "
                       "trust it and test the connection.", host=host),
             "link": url_for("machines.index"), "link_text": _("Machines")}]


# ----------------------------------------------------------------------------
# What is asked before a save
# ----------------------------------------------------------------------------

def _settings_now() -> dict:
    """The configuration as it is; the last version kept when the file has a mistake that is
    being put right, as nothing can be read from it."""
    file = read_file(current_app)
    if not file.error:
        return file.settings
    path = current_app.config["CONFIG_PATH"]
    last = next(iter(history.versions(path)), None)
    return parse(history.read_version(path, last["id"]) or "")[0] if last else {}


def snapshots_removed(written: str | None) -> list[dict]:
    """Per task the snapshots that the next backup removes once *written* is saved, and would
    not as it is now (``web.keeping_less``)."""
    return keeping_less.removed(_settings_now(), parse(written)[0]) if written else []


def removal_notes(written: str | None) -> list[dict]:
    """The same as notes of a form, as it is typed; none while the page asks about exactly
    these snapshots (``asked``, in ``_confirm_save.html``)."""
    removed = snapshots_removed(written)
    if keeping_less.fingerprint(removed) == request.form.get("asked"):
        return []
    return [{"text": text} for text in keeping_less.notes(removed)]


def to_confirm(written: str, stores: bool = False) -> dict | None:
    """What to confirm before *written* is saved: that it makes the next backup remove
    snapshots and, with *stores*, that it has another store than now.

    Returns:
        None when there is nothing to confirm, or the form says it was; else ``stores``,
        ``removed`` (``snapshots_removed()``) with its ``fingerprint``, and ``token``,
        which the form gives back as ``confirmed``: it stands for what the page said, so a
        change after it is asked again.
    """
    changed = stores and bool(_changed_stores(written))
    removed = snapshots_removed(written)
    parts = []
    if changed:
        config = parse(written)[0]
        parts += [config["dir_backup_local"], config["dir_backup_remote"]]
    fingerprint = keeping_less.fingerprint(removed)
    if removed:
        parts.append(fingerprint)
    token = " | ".join(parts)
    if not parts or request.form.get("confirmed") == token:
        return None
    return {"stores": changed, "removed": removed, "fingerprint": fingerprint,
            "token": token}


# ----------------------------------------------------------------------------
# The editor
# ----------------------------------------------------------------------------

def editor_text(file: ConfigFile) -> str:
    """The text the editor starts with: the file, or an example while there is none."""
    return file.text if file.exists else _empty_template()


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
