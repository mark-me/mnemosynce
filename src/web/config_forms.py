"""What the forms do that change the configuration, on their own page and in the setup wizard.

``web.settings_form`` and ``web.task_form`` turn a form into settings and write those into a text.
Here is what comes around that: the configuration as it would be written, whether it passes the
checks (``web.config_save``), and what the form says about it before it is saved.
"""

import logging
import subprocess
from pathlib import Path

from flask import abort, current_app, request, url_for

from web import settings_form, task_form
from web.config_file import ConfigFile, parse, read_config, read_file, tasks_of
from web.config_save import config_errors, missing_folders
from web.config_text import TaskNotFound, split_location
from web.i18n import _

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


def store_to_confirm(written: str) -> dict | None:
    """What to confirm before *written* is saved, when it has another store
    than now and the form does not say it was confirmed: ``confirmed`` holds
    the stores the page said it for."""
    if not _changed_stores(written):
        return None
    config = parse(written)[0]
    stores = f"{config['dir_backup_local']} | {config['dir_backup_remote']}"
    if request.form.get("confirmed") == stores:
        return None
    return {"notes": settings_notes(written), "stores": stores}


# ----------------------------------------------------------------------------
# A task
# ----------------------------------------------------------------------------

def task_or_404(parsed: dict, name: str) -> dict:
    task = next((t for t in tasks_of(parsed) if t.get("name") == name), None)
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
    task = next((t for t in tasks_of(parse(written)[0]) if t.get("name") == name), None)
    return [{"text": w} for w in missing_folders({"tasks": [task]})] if task else []


def _trusted(host: str) -> bool:
    """Whether known_hosts has a key for ``host``, as the connection test
    page trusts one."""
    known_hosts = Path(current_app.config["DATA_ROOT"]) / "ssh" / "known_hosts"
    if not known_hosts.exists():
        return False
    try:
        check = subprocess.run(["ssh-keygen", "-F", host, "-f", str(known_hosts)],
                               capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return check.returncode == 0


def untrusted_host_notes(location) -> list[dict]:
    """The note for a folder on another machine, ``user@host:/path``, whose
    host key is not trusted yet; none for a folder on this server."""
    kind, login, _path = split_location(location)
    host = login.rsplit("@", 1)[1] if kind == "remote" else ""
    if not host or _trusted(host):
        return []
    return [{"text": _("Mnemosynce has no trusted host key for %(host)s yet: "
                       "trust it and test the connection.", host=host),
             "link": url_for("connections.index"), "link_text": _("Connections")}]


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
