"""The task form: one task of ``backup_config.yml`` as form fields, and back.

``apply()`` writes a task into the text of the configuration and ``delete()``
takes one out. Both change only their own lines (``web.config_text``), so the
rest of the file stays as it was: its comments, the order of the tasks and of
their fields, its quoting and indentation, and the fields the form does not
know, in the task as well. A field the form shows is changed only when its
value changed; an unchanged field keeps its comments.

The form's values are what the browser posts, all text: ``task_values()``
turns them into the task's fields, with the type the configuration takes
(a whole number for a number, a list for the excludes), and None for a field
to leave out. A value that is not of the right type, such as ``abc`` for the
days, is kept as text, so the editor's checks refuse it with their message.

What runs before the backup is a block of fields for each command or dump. The
names of the first block are ``before_kind``, ``before_command`` and ``dump_…``,
those of the others end in ``_2``, ``_3`` and so on, in their order; a number can
be missing. ``before_blocks()`` gives these ends.
"""

import re

from backup_server.config_file import text_list
from backup_server.dumps import DATABASES, each_before
from web import retention_form
from web.config_text import (
    add_task,
    delete_task,
    join_location,
    number,
    set_settings,
    split_location,
)

# The task fields the form shows, in the order a new task gets them
FIELDS = ("name", "dir_source", "excludes", "keep_large_files", "before_backup",
          "before_backup_timeout", "schedule", "sync_bandwidth_limit", "retention",
          "stale_after_days")

# The fields the setup wizard asks for
SETUP_FIELDS = ("name", "dir_source", "excludes", "keep_large_files", "before_backup",
                "before_backup_timeout")

# What the form asks of each ready-made dump, in the order it shows them
DUMP_FIELDS = ("container", "database", "user", "file", "to")

_BEFORE_RE = re.compile(r"before_kind(?:_([1-9]\d{0,3}))?", re.ASCII)

DEFAULT_CRON = "0 3 * * *"


def apply(text: str, old_name: str | None, values: dict) -> str:
    """The configuration with a task written into it.

    Args:
        text: The configuration as it is.
        old_name: The name of the task the form edits; None for a new task,
            which goes at the end.
        values: The task's fields, as ``task_values()`` gives them: a field
            with None is left out.

    Returns:
        The configuration as it is to be written.

    Raises:
        web.config_text.TaskNotFound: When there is no task named ``old_name``.
        yaml.YAMLError: When the text is not valid YAML.
        ValueError: When the configuration is not one a task can be written
            into.
    """
    if old_name is None:
        return add_task(text, {field: values[field] for field in FIELDS
                               if values.get(field) is not None})
    return set_settings(text, {field: values.get(field) for field in FIELDS}, FIELDS, old_name)


def apply_setup(text: str, old_name: str | None, values: dict) -> str:
    """As ``apply()``, with only the fields the setup wizard asks for: another
    field that the task has stays as it is."""
    values = {field: values.get(field) for field in SETUP_FIELDS}
    if old_name is None:
        return apply(text, None, values)
    return set_settings(text, values, FIELDS, old_name)


def delete(text: str, name: str) -> str:
    """The configuration without the task ``name``; for what it raises, see
    ``apply()``."""
    return delete_task(text, name)


# ----------------------------------------------------------------------------
# The form's values
# ----------------------------------------------------------------------------

def before_blocks(form) -> list[str]:
    """What the names of the fields end in, of each block of the form for what runs before
    the backup, in their order: nothing for the first."""
    numbers = {int(match[1] or 1): match[0].removeprefix("before_kind")
               for match in map(_BEFORE_RE.fullmatch, form) if match}
    return [numbers[number] for number in sorted(numbers)]


def _before_value(form, end: str):
    """What one block has to run before the backup; None for nothing."""
    get = lambda key: (form.get(key + end) or "").strip()  # noqa: E731
    match get("before_kind"):
        case "command":
            return get("before_command")
        case "dump":
            kind = get("dump_kind")
            return {kind: {f: get(f"dump_{f}") for f in DUMP_FIELDS
                           if f in sum(DATABASES.get(kind, ((), ())), ()) and get(f"dump_{f}")}}
    return None


def task_values(form, current: dict | None = None, global_cron: str | None = None) -> dict:
    """The task's fields from the form's values.

    Args:
        form: The posted form: a mapping of field names to text.
        current: The task as it is in the configuration, for a schedule that
            is switched off, which keeps the cron expression the task had, and
            for a list of one before the backup, which stays a list. A form without a
            block for what runs before the backup leaves that as it is there.
        global_cron: The cron expression of the global schedule, for a task
            whose own schedule is switched off and that had none.

    Returns:
        Per field in ``FIELDS`` its value, or None to leave it out.
    """
    current = current or {}
    get = lambda key: (form.get(key) or "").strip()  # noqa: E731
    values: dict = {"name": get("name")}

    values["dir_source"] = join_location(get("source_kind"), get("source_login"),
                                         get("source_path"))

    for field in ("excludes", "keep_large_files"):
        lines = [line.strip() for line in (form.get(field) or "").splitlines()]
        values[field] = [line for line in lines if line] or None

    blocks = before_blocks(form)
    before = [value for end in blocks if (value := _before_value(form, end)) is not None]
    had = current.get("before_backup")
    # A list only for more than one, or where the file already has a list of one
    as_list = len(before) > 1 or (before and isinstance(had, list) and len(had) == 1)
    values["before_backup"] = before if as_list else before[0] if before else None
    values["before_backup_timeout"] = number(get("before_timeout")) if before else None
    if not blocks:
        values |= {field: current.get(field) for field in ("before_backup",
                                                           "before_backup_timeout")}

    schedule = get("schedule_kind")
    values["schedule"] = None
    if schedule == "own":
        values["schedule"] = {"cron": get("cron"), "enabled": True}
    elif schedule == "none":
        had = current.get("schedule") if isinstance(current.get("schedule"), dict) else {}
        values["schedule"] = {"cron": had.get("cron") or global_cron or DEFAULT_CRON,
                              "enabled": False}

    limit = get("sync_bandwidth_limit")
    values["sync_bandwidth_limit"] = 0 if limit == "0" else (limit or None)
    values["retention"] = retention_form.setting(form, current)
    values["stale_after_days"] = number(get("stale_after_days"))
    return values


def before_fields(before=None, end: str = "") -> dict:
    """The fields of one block, for one thing to run before the backup, or for nothing;
    their names end in *end*."""
    values = {"before_kind": "none", "before_command": "", "dump_kind": "postgres",
              **{f"dump_{field}": "" for field in DUMP_FIELDS}}
    if isinstance(before, dict) and len(before) == 1:
        kind, names = next(iter(before.items()))
        values.update(before_kind="dump", dump_kind=str(kind))
        for field, value in (names or {}).items() if isinstance(names, dict) else []:
            values[f"dump_{field}"] = str(value)
    elif before is not None:
        values.update(before_kind="command", before_command=str(before))
    return {name + end: value for name, value in values.items()}


def before_context(values: dict) -> dict:
    """What the template of the blocks needs, for the form's *values*."""
    return {"databases": DATABASES, "dump_fields": DUMP_FIELDS,
            "before_blocks": before_blocks(values),
            "another": before_fields({"postgres": None}, "_0")}


def typed_values(form) -> dict:
    """The form's values as they were posted, to show the form again."""
    return dict.fromkeys(form_values(None), "") | form.to_dict()


def form_values(task: dict | None) -> dict:
    """The form's values for a task as it is in the configuration; for a new
    task, those of an empty one."""
    task = task or {}
    kind, login, path = split_location(task.get("dir_source"))
    schedule = task.get("schedule") if isinstance(task.get("schedule"), dict) else None
    values = {
        "name": str(task.get("name") or ""),
        "source_kind": kind,
        "source_login": login,
        "source_path": path,
        **{field: "\n".join(map(str, text_list(task.get(field))))
           for field in ("excludes", "keep_large_files")},
        "before_timeout": str(task.get("before_backup_timeout") or ""),
        "schedule_kind": "global",
        "cron": DEFAULT_CRON,
        "sync_bandwidth_limit": str(task["sync_bandwidth_limit"])
        if task.get("sync_bandwidth_limit") is not None else "",
        **retention_form.form_values(task),
        "stale_after_days": str(task.get("stale_after_days") or ""),
    }
    before = [one["before_backup"] for one in each_before(task)] or [None]
    for place, one in enumerate(before, 1):
        values.update(before_fields(one, "" if place == 1 else f"_{place}"))
    if schedule:
        values["cron"] = str(schedule.get("cron") or DEFAULT_CRON)
        values["schedule_kind"] = "own" if schedule.get("enabled") else "none"
    return values
