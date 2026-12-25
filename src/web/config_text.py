"""What writes into ``backup_config.yml`` and leaves the rest of it as it was,
for the task form (``web.task_form``), the form for the general settings
(``web.settings_form``) and the Schedule page (``web.scheduler``).

The fields of a form are text: ``number()`` and ``join_location()`` turn them
into values of the configuration, ``split_location()`` turns one back.

``set_settings()`` writes settings at the top level of the file or in a task.
It changes only the lines of a setting that changed, so everything else stays
as it was, to the letter. ``round_trip()`` and ``dump()`` do it with
ruamel.yaml, which also takes a file whose lines cannot be changed one by one,
but can lose a comment next to what it takes out.
"""

import io
import re
import textwrap
from collections.abc import Callable

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.error import YAMLError as RoundTripError
from ruamel.yaml.util import load_yaml_guess_indent


class TaskNotFound(LookupError):
    """There is no task of that name in the configuration."""


_REMOTE_RE = re.compile(r"^(?P<login>[^@/\s]+@[^:/\s]+):(?P<path>.*)$")
_WHOLE_RE = re.compile(r"^\d{1,9}$")


def number(text: str | None):
    """A whole number when the text is one, else the text, for the checks to
    refuse; None when empty."""
    text = (text or "").strip()
    if not text:
        return None
    return int(text) if _WHOLE_RE.match(text) else text


def split_location(value) -> tuple[str, str, str]:
    """A folder as a form shows it: ``local`` or ``remote``, the login of its
    machine (``user@host``, empty for a local folder) and the path."""
    text = str(value or "")
    remote = _REMOTE_RE.match(text)
    if remote:
        return "remote", remote.group("login"), remote.group("path")
    return "local", "", text


def join_location(kind: str, login: str, path: str) -> str:
    """The folder ``split_location()`` splits; empty when nothing is filled in."""
    if kind == "remote" and (login or path):
        return f"{login}:{path}"
    return path


# ----------------------------------------------------------------------------
# The configuration's text, round trip
# ----------------------------------------------------------------------------

def round_trip(text: str):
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


def dump(yaml: YAML, data) -> str:
    out = io.StringIO()
    yaml.dump(data, out)
    return out.getvalue()


# ----------------------------------------------------------------------------
# Settings, line by line
# ----------------------------------------------------------------------------

def set_settings(text: str, values: dict, order: tuple[str, ...], task: str | None = None) -> str:
    """The configuration with settings changed at its top level, or in a task.

    A setting is written again only when its value differs from the one
    Mnemosynce reads in the file. A comment behind a setting stays when its
    value changes and goes when the setting is taken out; comments on lines of
    their own stay.

    Args:
        text: The configuration as it is.
        values: Per setting its new value; None takes the setting out. A
            setting that is not named here stays as it is. A value with
            settings of its own, such as a schedule, changes only those: the
            others in it stay.
        order: The settings in the order a file has them: a new one goes
            after the nearest one before it here that the file has.
        task: The name of the task to change them in.

    Returns:
        The configuration as it is to be written.

    Raises:
        yaml.YAMLError: When the text is not valid YAML; its ``problem_mark``
            has the line.
        TaskNotFound: When there is no such task.
        ValueError: When the settings cannot be written into the text, such as
            one that is not made of settings.
    """
    wanted = _data(text)
    path = () if task is None else ("tasks", _task_index(wanted, task))
    target = _at(wanted, path)
    changes = {}
    for key in (key for key in order if key in values):
        value = values[key]
        if value is None:
            if key in target:
                del target[key]
                changes[key] = None
            continue
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            value = {**target[key], **value}
        if key not in target or not _same(target[key], value):
            changes[key] = target[key] = value
    if not changes:
        return text
    for write in (_line_by_line, _round_trip_changes):
        try:
            written = write(text, changes, order, path)
            if _data(written) == wanted:
                return written
        except (yaml.YAMLError, RoundTripError, ValueError, LookupError, TypeError):
            continue
    raise ValueError("The settings cannot be written into the configuration.")


def _data(text: str) -> dict:
    data = yaml.safe_load(text)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("The configuration is not a YAML mapping.")
    return data


def _task_index(data: dict, name: str) -> int:
    tasks = data.get("tasks")
    for index, task in enumerate(tasks if isinstance(tasks, list) else []):
        if isinstance(task, dict) and task.get("name") == name:
            return index
    raise TaskNotFound(name)


def _at(data, path: tuple):
    for part in path:
        data = data[part]
    return data


def _same(one, other) -> bool:
    """Equal and of the same type: 1 is not true."""
    return type(one) is type(other) and one == other


def _round_trip_changes(text: str, changes: dict, order: tuple[str, ...], path: tuple) -> str:
    """The changes written with ruamel.yaml, for a file that cannot be changed line by line."""
    writer, data = round_trip(text)
    target = _at(data, path)
    for key, value in changes.items():
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value
    return dump(writer, data)


def _line_by_line(text: str, changes: dict, order: tuple[str, ...], path: tuple) -> str:
    def find(text: str) -> list[tuple]:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        for part in path:
            node = node.value[part] if isinstance(part, int) else _entry(_entries(node), part)[1]
        return _entries(node)

    for key, value in changes.items():
        if value is None:
            text = _take_out(text, find(text), key)
        else:
            text = _put(text, find, key, value, order)
    return text


def _entries(node) -> list[tuple]:
    """The key and value nodes of a mapping, in the order of the file."""
    if node is None:
        return []
    if not isinstance(node, yaml.MappingNode) or node.flow_style:
        raise ValueError("The settings are between braces.")
    return node.value


def _entry(entries: list[tuple], key: str) -> tuple | None:
    """The entry of a setting: the last one counts, when there are more."""
    found = next((e for e in reversed(entries) if e[0].value == key), None)
    if found and found[1].start_mark.index < found[0].start_mark.index:
        raise ValueError("The value refers to that of another setting.")
    return found


def _line_start(text: str, index: int) -> int:
    return text.rfind("\n", 0, index) + 1


def _end(text: str, node) -> int:
    """Where the lines of a value end: the start of the line after its last."""
    if isinstance(node, yaml.CollectionNode) and not node.flow_style:
        last = node.value[-1]
        return _end(text, last[1] if isinstance(last, tuple) else last)
    end = node.end_mark.index
    if isinstance(node, yaml.ScalarNode) and node.style in ("|", ">"):
        # Its end is the start of what comes next: blank lines and comments
        # before that are not part of it
        while end > node.start_mark.index:
            start = _line_start(text, end - 1)
            line = text[start:end].strip()
            if line and not line.startswith("#"):
                return end
            end = start
    newline = text.find("\n", end)
    return len(text) if newline < 0 else newline + 1


def _take_out(text: str, entries: list[tuple], key: str) -> str:
    for index, (name, node) in reversed(list(enumerate(entries))):
        if name.value != key:
            continue
        begin, start = _line_start(text, name.start_mark.index), name.start_mark.index
        if text[begin:start].strip():    # the first of a task, on the line of its dash
            text = text[:start] + text[entries[index + 1][0].start_mark.index:]
        else:
            text = text[:begin] + text[_end(text, node):]
    return text


def _written(value, flow: bool = False) -> str:
    """A value as PyYAML writes it, as PyYAML reads it: with quotes where a
    text would otherwise be read as something else, such as "no"."""
    return yaml.safe_dump(value, allow_unicode=True, width=float("inf"), sort_keys=False,
                          default_flow_style=flow)


def _put(text: str, find: Callable[[str], list[tuple]], key: str, value,
         order: tuple[str, ...]) -> str:
    entries = find(text)
    column = entries[0][0].start_mark.column if entries else 0
    lines = textwrap.indent(_written({key: value}), " " * column)
    if not (entry := _entry(entries, key)):
        return _insert(text, lines, _place(text, entries, key, order))

    name, node = entry
    start, end = node.start_mark.index, node.end_mark.index
    if isinstance(node, yaml.CollectionNode) and node.flow_style:
        return text[:start] + _written(value, flow=True).strip() + text[end:]
    if isinstance(node, yaml.MappingNode) and isinstance(value, dict):
        old = yaml.safe_load(yaml.serialize(node))
        for part, new in value.items():
            if part not in old or not _same(old[part], new):
                text = _put(text, lambda t: _entries(_entry(find(t), key)[1]), part, new,
                            tuple(value))
        return text
    plain = isinstance(node, yaml.ScalarNode) and node.style not in ("|", ">")
    if plain and not isinstance(value, (dict, list)):
        space = "" if text[start - 1:start].isspace() else " "
        return text[:start] + space + lines[column + len(key) + 2:-1] + text[end:]
    return text[:name.start_mark.index] + lines[column:] + text[_end(text, node):]


def _place(text: str, entries: list[tuple], key: str, order: tuple[str, ...]) -> int:
    """Where a new setting goes: after the nearest one before it in ``order``,
    otherwise before the first one there is."""
    there = {name.value: node for name, node in entries}
    for earlier in reversed(order[:order.index(key)]):
        if earlier in there:
            return _end(text, there[earlier])
    return _line_start(text, entries[0][0].start_mark.index) if entries else len(text)


def _insert(text: str, lines: str, at: int) -> str:
    before = text[:at]
    return before + ("\n" if before and not before.endswith("\n") else "") + lines + text[at:]
