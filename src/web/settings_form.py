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

from backup_server.config_file import email_addresses
from web.config_text import join_location, number, set_settings, split_location

# The settings the form shows, in the order a file has them
FIELDS = ("dir_backup_local", "dir_backup_remote", "email_sender", "email_report",
          "email_admin", "store_warning_days", "sync_bandwidth_limit", "monthly_check")


def apply(text: str, values: dict) -> str:
    """The configuration with the settings written into it, as
    ``web.config_text.set_settings()`` does: also for what it raises.

    Args:
        text: The configuration as it is.
        values: The settings, as ``settings_values()`` gives them.
    """
    return set_settings(text, values, FIELDS)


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
    for key in ("email_sender", "email_report", "email_admin"):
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
