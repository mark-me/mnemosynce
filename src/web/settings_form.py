"""The form for the general settings: the settings of ``backup_config.yml``
that concern every task, as form fields, and back.

The form's values are what the browser posts, all text: ``form_values()``
gives them for a configuration, ``settings_values()`` turns them into settings
with the type the configuration takes, and None for one to leave out, so its
default counts. A value that is not of the right type, such as ``abc`` for the
days, is kept as text, so the editor's checks refuse it with their message.

``apply()`` writes the settings that changed into the text of the
configuration and leaves the rest as it was. When the tasks run and when
reports are emailed is set on the Schedule page.
"""

import yaml

from backup_server.config_file import email_addresses
from web.config_text import join_location, number, set_settings, split_location

# The settings the form shows, in the order a file has them
EMAIL_FIELDS = ("email_sender", "email_report", "email_admin")
FIELDS = ("dir_backup_local", "dir_backup_remote", *EMAIL_FIELDS,
          "store_warning_days", "sync_bandwidth_limit", "monthly_check")


# The settings the first step of the setup wizard asks for
SETUP_FIELDS = ("dir_backup_local", "dir_backup_remote", *EMAIL_FIELDS)

# What the setup wizard starts a new configuration from
_NEW = """\
# Mnemosynce configuration

# Where the snapshots go: on this server, and their second copy
dir_backup_local: ""
dir_backup_remote: ""

# Who the emails are from (email_sender) and who gets the reports
# (email_report). Without these addresses no email is sent
email_sender: ""
email_report: ""

# When the backups run, for every task without a schedule of its own
schedule:

# What to back up: each task has a name and a source
tasks: []
"""


def apply(text: str, values: dict) -> str:
    """The configuration with the settings written into it, as
    ``web.config_text.set_settings()`` does: also for what it raises.

    Args:
        text: The configuration as it is.
        values: The settings, as ``settings_values()`` gives them.
    """
    return set_settings(text, values, FIELDS)


def apply_setup(text: str, values: dict) -> str:
    """The configuration with the stores and the email addresses written into
    it, and nothing else of *values*. One that has no settings yet gets a
    comment per part, and one without tasks an empty list, as the setup
    wizard asks for the tasks after this. It raises what ``apply()`` does.
    """
    if all(not line.strip() or line.lstrip().startswith("#") for line in text.splitlines()):
        text = f"{text.rstrip()}\n\n{_NEW}" if text.strip() else _NEW
    values = {key: values[key] for key in SETUP_FIELDS if key in values}
    config = yaml.safe_load(text)
    if isinstance(config, dict) and config.get("tasks") is None:
        values["tasks"] = []
    return set_settings(text, values, (*FIELDS, "tasks"))


def settings_values(form, current: dict | None = None) -> dict:
    """The settings from the form's values.

    Args:
        form: The posted form: a mapping of field names to text.
        current: The configuration as it is, for the monthly check: it is on
            by default, and is written only when it was there or is off.

    Returns:
        Per setting its value, or None to leave it out. A store is there only
        when the form has its field, so a form without the stores leaves them
        as they are.
    """
    get = lambda key: (form.get(key) or "").strip()  # noqa: E731
    values: dict = {}
    if "local_path" in form:
        values["dir_backup_local"] = get("local_path") or None
    if "remote_path" in form:
        values["dir_backup_remote"] = join_location(
            get("remote_kind"), get("remote_login"), get("remote_path")) or None

    email = bool(get("email"))
    for key in EMAIL_FIELDS:
        values[key] = (get(key) or None) if email else None

    values["store_warning_days"] = number(get("store_warning_days"))
    limit = get("sync_bandwidth_limit")
    values["sync_bandwidth_limit"] = 0 if limit == "0" else (limit or None)
    if not get("monthly_check"):
        values["monthly_check"] = False
    else:
        values["monthly_check"] = True if "monthly_check" in (current or {}) else None
    return values


def form_values(config: dict | None) -> dict:
    """The form's values for a configuration; a setting that is not in it is
    empty, and the form shows its default."""
    config = config or {}
    text = lambda key: "" if config.get(key) is None else str(config[key])  # noqa: E731
    remote_kind, remote_login, remote_path = split_location(config.get("dir_backup_remote"))
    return {
        "local_path": text("dir_backup_local"),
        "remote_kind": remote_kind,
        "remote_login": remote_login,
        "remote_path": remote_path,
        "email": "on" if email_addresses(config) else "",
        "email_sender": text("email_sender"),
        "email_report": text("email_report"),
        "email_admin": text("email_admin"),
        "store_warning_days": text("store_warning_days"),
        "sync_bandwidth_limit": text("sync_bandwidth_limit"),
        "monthly_check": "" if config.get("monthly_check", True) is False else "on",
    }
