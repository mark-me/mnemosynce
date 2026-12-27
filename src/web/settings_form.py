"""The form for the general settings: the settings of ``backup_config.yml``
that concern every task, as form fields, and back.

The form's values are what the browser posts, all text: ``form_values()``
gives them for a configuration, ``settings_values()`` turns them into settings
with the type the configuration takes, and None for one to leave out, so its
default counts. A value that is not of the right type, such as ``abc`` for the
days, is kept as text, so the editor's checks refuse it with their message.

``apply()`` writes the settings that changed into the text of the
configuration and leaves the rest as it was. When the tasks run is set on the
Schedule page.
"""

import yaml

from backup_server.config_file import (
    DEFAULT_EMAIL_WHEN,
    DEFAULT_SUMMARY_DAY,
    DEFAULT_SUMMARY_TIME,
    email_addresses,
    email_errors,
    summary_time,
)
from backup_server.language import ENGLISH, languages
from web import retention_form
from web.config_text import join_location, number, set_settings, split_location

# The settings the form shows, in the order a file has them
EMAIL_FIELDS = ("email_sender", "email_report", "email_admin")
REPORT_DEFAULTS = {"email_when": DEFAULT_EMAIL_WHEN, "email_summary_day": DEFAULT_SUMMARY_DAY,
                   "email_summary_time": DEFAULT_SUMMARY_TIME}
FIELDS = ("dir_backup_local", "dir_backup_remote", *EMAIL_FIELDS, "language",
          "store_warning_days", "sync_bandwidth_limit", "retention", "monthly_check",
          *REPORT_DEFAULTS)


# The settings the first step of the setup wizard asks for
SETUP_FIELDS = ("dir_backup_local", "dir_backup_remote", *EMAIL_FIELDS, "language")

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
    """The configuration with the stores, the email addresses and the language of the emails
    written into it, and nothing else of *values*. One that has no settings yet gets a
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
        current: The configuration as it is, for the settings with a default
            that the form shows as a choice: the monthly check and when
            reports are emailed. The default is written only when the setting
            was there already.

    Returns:
        Per setting its value, or None to leave it out. A store, and when
        reports are emailed, is there only when the form has its field, so a
        form without them leaves them as they are.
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
    if "language" in form:
        # English is what counts without the setting
        chosen = get("language")
        values["language"] = None if chosen == ENGLISH and "language" not in (current or {}) \
            else chosen or None

    values["store_warning_days"] = number(get("store_warning_days"))
    limit = get("sync_bandwidth_limit")
    values["sync_bandwidth_limit"] = 0 if limit == "0" else (limit or None)
    values["retention"] = retention_form.setting(form, current or {})
    if not get("monthly_check"):
        values["monthly_check"] = False
    else:
        values["monthly_check"] = True if "monthly_check" in (current or {}) else None
    return values | _report_values(form, current or {})


def _report_values(form, current: dict) -> dict:
    """When reports are emailed, from the form's values. A setting that means
    the same as before stays as it is written, such as ``Friday`` or ``8:30``."""
    shown = _shown_report_values(current)
    values = {}
    for key, default in REPORT_DEFAULTS.items():
        if key not in form:
            continue
        typed = form[key].strip()
        if not typed and form.get("email_when") != "weekly":
            continue  # the day and time are not in use, nor on the page
        if key not in current:
            values[key] = None if typed == default else typed
        else:
            same = typed == shown[key] and not email_errors({key: current[key]})
            values[key] = current[key] if same else typed
    return values


def _shown_report_values(config: dict) -> dict:
    """When reports are emailed, as the form shows it, with the defaults filled in."""
    at = summary_time(config.get("email_summary_time", DEFAULT_SUMMARY_TIME))
    return {
        "email_when": str(config.get("email_when", DEFAULT_EMAIL_WHEN)),
        "email_summary_day": str(config.get("email_summary_day", DEFAULT_SUMMARY_DAY)).lower(),
        "email_summary_time": f"{at[0]:02d}:{at[1]:02d}" if at else DEFAULT_SUMMARY_TIME,
    }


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
        "language": language if (language := text("language")) in languages() else ENGLISH,
        "store_warning_days": text("store_warning_days"),
        "sync_bandwidth_limit": text("sync_bandwidth_limit"),
        **retention_form.form_values(config),
        "monthly_check": "" if config.get("monthly_check", True) is False else "on",
        **_shown_report_values(config),
    }
