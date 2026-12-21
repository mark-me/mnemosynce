"""The task form: one task of ``backup_config.yml`` as form fields, and back.

``apply()`` writes a task into the text of the configuration and ``delete()``
takes one out. Both go through ruamel.yaml's round trip, so the rest of the
file stays as it was: its comments, the order of the tasks and of their
fields, its quoting and indentation, and the fields the form does not know,
in the task as well. A field the form shows is changed only when its value
changed; an unchanged field keeps its comments.

The form's values are what the browser posts, all text: ``task_values()``
turns them into the task's fields, with the type the configuration takes
(a whole number for a number, a list for the excludes), and None for a field
to leave out. A value that is not of the right type, such as ``abc`` for the
days, is kept as text, so the editor's checks refuse it with their message.
"""

import io
import re

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.util import load_yaml_guess_indent

from backup_server.dumps import DATABASES

# The task fields the form shows, in the order a new task gets them
FIELDS = ("name", "dir_source", "excludes", "before_backup", "before_backup_timeout",
          "schedule", "sync_bandwidth_limit", "stale_after_days")

# What the form asks of each ready-made dump, in the order it shows them
DUMP_FIELDS = ("container", "database", "user", "file", "to")

DEFAULT_CRON = "0 3 * * *"

_REMOTE_RE = re.compile(r"^(?P<login>[^@/\s]+@[^:/\s]+):(?P<path>.*)$")
_WHOLE_RE = re.compile(r"^\d{1,9}$")


class TaskNotFound(LookupError):
    """There is no task of that name in the configuration."""


# ----------------------------------------------------------------------------
# The configuration's text, round trip
# ----------------------------------------------------------------------------

def _round_trip(text: str):
    """The YAML object and the data of ``text``, with its indentation, so
    that a dump writes the file as it was, but for what changed."""
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096          # never fold a long line that was one line
    # ``items``: how far a list item's fields are in from the list's key;
    # ``dash``: how far its dash is in
    items, dash = 2, 0
    if text.strip():
        _, guessed, guessed_dash = load_yaml_guess_indent(text)
        items, dash = guessed or 2, guessed_dash or 0
    yaml.indent(mapping=items - dash if dash and items > dash else items,
                sequence=items, offset=dash)
    data = yaml.load(text) if text.strip() else None
    return yaml, CommentedMap() if data is None else data


def _dump(yaml: YAML, data) -> str:
    out = io.StringIO()
    yaml.dump(data, out)
    return out.getvalue()


def _tasks(data) -> CommentedSeq:
    if not isinstance(data, dict):
        raise ValueError("The configuration is not a YAML mapping.")
    tasks = data.get("tasks")
    if tasks is None:
        tasks = data["tasks"] = CommentedSeq()
    if not isinstance(tasks, list):
        raise ValueError("'tasks' in the configuration is not a list.")
    return tasks


def _find(tasks, name: str) -> int:
    for index, task in enumerate(tasks):
        if isinstance(task, dict) and task.get("name") == name:
            return index
    raise TaskNotFound(name)


def _plain(value):
    """A value without ruamel's types, to compare it."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, str):
        return str(value)
    return value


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
        TaskNotFound: When there is no task named ``old_name``.
        ValueError: When the configuration is not one a task can be written
            into, such as text that is not YAML.
    """
    yaml, data = _round_trip(text)
    tasks = _tasks(data)
    if old_name is None:
        task = CommentedMap()
        tasks.append(task)
    else:
        task = tasks[_find(tasks, old_name)]
    for field in FIELDS:
        value = values.get(field)
        if value is None:
            task.pop(field, None)
        elif field not in task or _plain(task[field]) != _plain(value):
            task[field] = value
    return _dump(yaml, data)


def delete(text: str, name: str) -> str:
    """The configuration without the task ``name``."""
    yaml, data = _round_trip(text)
    tasks = _tasks(data)
    del tasks[_find(tasks, name)]
    return _dump(yaml, data)


# ----------------------------------------------------------------------------
# The form's values
# ----------------------------------------------------------------------------

def _number(text: str):
    """A whole number when the text is one, else the text, for the checks to
    refuse; None when empty."""
    text = (text or "").strip()
    if not text:
        return None
    return int(text) if _WHOLE_RE.match(text) else text


def task_values(form, current: dict | None = None, global_cron: str | None = None) -> dict:
    """The task's fields from the form's values.

    Args:
        form: The posted form: a mapping of field names to text.
        current: The task as it is in the configuration, for a schedule that
            is switched off: it keeps the cron expression the task had.
        global_cron: The cron expression of the global schedule, for a task
            whose own schedule is switched off and that had none.

    Returns:
        Per field in ``FIELDS`` its value, or None to leave it out.
    """
    current = current or {}
    get = lambda key: (form.get(key) or "").strip()  # noqa: E731
    values: dict = {"name": get("name")}

    if get("source_kind") == "remote":
        login, path = get("source_login"), get("source_path")
        values["dir_source"] = f"{login}:{path}" if login or path else ""
    else:
        values["dir_source"] = get("source_path")

    excludes = [line.strip() for line in (form.get("excludes") or "").splitlines()]
    values["excludes"] = [e for e in excludes if e] or None

    before = get("before_kind")
    values["before_backup"] = None
    if before == "command":
        values["before_backup"] = (form.get("before_command") or "").strip()
    elif before == "dump":
        kind = get("dump_kind")
        names = {f: get(f"dump_{f}") for f in DUMP_FIELDS
                 if f in sum(DATABASES.get(kind, ((), ())), ()) and get(f"dump_{f}")}
        values["before_backup"] = {kind: names}
    values["before_backup_timeout"] = _number(get("before_timeout")) if before != "none" \
        and before else None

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
    values["stale_after_days"] = _number(get("stale_after_days"))
    return values


def form_values(task: dict | None) -> dict:
    """The form's values for a task as it is in the configuration; for a new
    task, those of an empty one."""
    task = task or {}
    source = str(task.get("dir_source") or "")
    remote = _REMOTE_RE.match(source)
    before = task.get("before_backup")
    schedule = task.get("schedule") if isinstance(task.get("schedule"), dict) else None
    values = {
        "name": str(task.get("name") or ""),
        "source_kind": "remote" if remote else "local",
        "source_login": remote.group("login") if remote else "",
        "source_path": remote.group("path") if remote else source,
        "excludes": "\n".join(str(e) for e in task.get("excludes") or []
                              if isinstance(task.get("excludes"), list)),
        "before_kind": "none",
        "before_command": "",
        "dump_kind": "postgres",
        "before_timeout": str(task.get("before_backup_timeout") or ""),
        "schedule_kind": "global",
        "cron": DEFAULT_CRON,
        "sync_bandwidth_limit": str(task["sync_bandwidth_limit"])
        if task.get("sync_bandwidth_limit") is not None else "",
        "stale_after_days": str(task.get("stale_after_days") or ""),
    }
    for field in DUMP_FIELDS:
        values[f"dump_{field}"] = ""
    if isinstance(before, dict) and len(before) == 1:
        kind, names = next(iter(before.items()))
        values.update(before_kind="dump", dump_kind=str(kind))
        for field, value in (names or {}).items() if isinstance(names, dict) else []:
            values[f"dump_{field}"] = str(value)
    elif before is not None:
        values.update(before_kind="command", before_command=str(before))
    if schedule:
        values["cron"] = str(schedule.get("cron") or DEFAULT_CRON)
        values["schedule_kind"] = "own" if schedule.get("enabled") else "none"
    return values
