"""What writes into ``backup_config.yml`` and leaves the rest of it as it was,
for the task form (``web.task_form``), the form for the general settings
(``web.settings_form``) and the Schedule page (``web.scheduler``).

The fields of a form are text: ``number()`` and ``join_location()`` turn them
into values of the configuration, ``split_location()`` turns one back.

``set_settings()`` writes settings at the top level of the file or in a task,
``add_task()`` adds a task and ``delete_task()`` takes one out. They change only
the lines of what changed, so everything else stays as it was, to the letter. A
file whose lines cannot be changed one by one, such as one with its settings
between braces, is written with ruamel.yaml's round trip, which can lose a
comment next to what it takes out.
"""

import io
import re
import textwrap
from collections.abc import Callable
from difflib import SequenceMatcher

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError as RoundTripError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString
from ruamel.yaml.util import load_yaml_guess_indent

from backup_server.remote import remote


class TaskNotFound(LookupError):
    """There is no task of that name in the configuration."""


# Whether the dash of the first task is further in than ``tasks``
_INDENTED_RE = re.compile(r"^tasks:[^\n]*\n(?:[ \t]*(?:#[^\n]*)?\n)*[ ]+-", re.MULTILINE)
# A value with settings of its own that can also hold fields Mnemosynce does not know
_WITH_OTHERS = ("schedule",)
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
    there = remote(text, as_written=True)
    if there:
        return "remote", there.login, there.path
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
            setting that is not named here stays as it is, and so does a
            field of a schedule that its new value does not have.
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
        if key in _WITH_OTHERS and isinstance(target.get(key), dict):
            value = {**target[key], **value}
        if key not in target or not _same(target[key], value):
            changes[key] = target[key] = value
    if not changes:
        return text
    return _first_right(wanted, lambda: _line_by_line(text, changes, order, path),
                        lambda: _round_trip_changes(text, changes, path))


def add_task(text: str, task: dict) -> str:
    """The configuration with a new task after the others, in the style of the
    file; for what it raises, see ``set_settings()``."""
    wanted = _data(text)
    if not isinstance(wanted.setdefault("tasks", []) or [], list):
        raise ValueError("'tasks' in the configuration is not a list.")
    wanted["tasks"] = [*(wanted["tasks"] or []), task]

    def line_by_line() -> str:
        tasks = _task_nodes(text)
        first = tasks[0].value[0][0].start_mark        # the first setting of the first task
        dash = text[_line_start(text, first.index):first.index].index("-")
        lines = textwrap.indent(_written(task, indented=_indented(text)), " " * first.column)
        return _insert(text, " " * dash + "-" + lines[dash + 1:], _end(text, tasks[-1]))

    def round_tripped() -> str:
        writer, data = round_trip(text)
        if data.get("tasks") is None:
            data["tasks"] = CommentedSeq()
        data["tasks"].append(_quoted(task))
        return dump(writer, data)

    return _first_right(wanted, line_by_line, round_tripped)


def delete_task(text: str, name: str) -> str:
    """The configuration without a task. A comment on a line of its own stays,
    also the one above the task; for what it raises, see ``set_settings()``."""
    wanted = _data(text)
    index = _task_index(wanted, name)
    del wanted["tasks"][index]

    def line_by_line() -> str:
        node = _task_nodes(text)[index]
        written = text[:_line_start(text, node.start_mark.index)] + text[_end(text, node):]
        if wanted["tasks"]:
            return written
        # The last one: an empty list, as a list without anything is no list
        empty = _entry(_entries(yaml.compose(written, Loader=yaml.SafeLoader)), "tasks")[1]
        at = empty.start_mark.index
        return written[:at] + " []" + written[at:]

    def round_tripped() -> str:
        writer, data = round_trip(text)
        del data["tasks"][index]
        return dump(writer, data)

    return _first_right(wanted, line_by_line, round_tripped)


def _first_right(wanted: dict, *writers: Callable[[], str]) -> str:
    """What the first of the writers gives that Mnemosynce reads as *wanted*."""
    for write in writers:
        try:
            written = write()
            if _data(written) == wanted:
                return written
        except (yaml.YAMLError, RoundTripError, ValueError, LookupError, TypeError,
                AttributeError):
            continue
    raise ValueError("This cannot be written into the configuration.")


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


def _quoted(value):
    """A value for ruamel.yaml, with quotes around a text that PyYAML, which
    reads the file, would take for something else, such as "no"."""
    if isinstance(value, dict):
        return {key: _quoted(part) for key, part in value.items()}
    if isinstance(value, list):
        return [_quoted(part) for part in value]
    if isinstance(value, str) and yaml.safe_dump(value)[0] in "'\"":
        return DoubleQuotedScalarString(value)
    return value


def _round_trip_changes(text: str, changes: dict, path: tuple) -> str:
    """The changes written with ruamel.yaml, for a file that cannot be changed line by line."""
    writer, data = round_trip(text)
    target = _at(data, path)
    for key, value in changes.items():
        if value is None:
            target.pop(key, None)
        else:
            target[key] = _quoted(value)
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


def _task_nodes(text: str) -> list:
    tasks = _entry(_entries(yaml.compose(text, Loader=yaml.SafeLoader)), "tasks")[1]
    if not isinstance(tasks, yaml.SequenceNode) or tasks.flow_style:
        raise ValueError("The tasks are between brackets.")
    return tasks.value


def _indented(text: str) -> bool:
    """Whether the dashes of a list are further in than its name, as those of the tasks are."""
    return bool(_INDENTED_RE.search(text))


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


class _IndentedDumper(yaml.SafeDumper):
    """Writes the dashes of a list further in than its name."""

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def _written(value, flow: bool = False, indented: bool = False) -> str:
    """A value as PyYAML writes it, as PyYAML reads it: with quotes where a
    text would otherwise be read as something else, such as "no"."""
    return yaml.dump(value, Dumper=_IndentedDumper if indented else yaml.SafeDumper,
                     allow_unicode=True, width=float("inf"), sort_keys=False,
                     default_flow_style=flow)


def _put(text: str, find: Callable[[str], list[tuple]], key: str, value,
         order: tuple[str, ...]) -> str:
    entries = find(text)
    column = entries[0][0].start_mark.column if entries else 0
    lines = textwrap.indent(_written({key: value}, indented=_indented(text)), " " * column)
    if not (entry := _entry(entries, key)):
        return _insert(text, lines, _place(text, entries, key, order))

    name, node = entry
    start, end = node.start_mark.index, node.end_mark.index
    if isinstance(node, yaml.CollectionNode) and node.flow_style:
        return text[:start] + _written(value, flow=True).strip() + text[end:]
    if isinstance(node, yaml.MappingNode) and isinstance(value, dict):
        return _put_settings(text, lambda t: _entry(find(t), key)[1], value)
    if isinstance(node, yaml.SequenceNode) and isinstance(value, list) and value:
        return _put_items(text, lambda t: _entry(find(t), key)[1], value)
    plain = isinstance(node, yaml.ScalarNode) and node.style not in ("|", ">")
    if plain and not isinstance(value, (dict, list)):
        space = "" if text[start - 1:start].isspace() else " "
        return text[:start] + space + lines[column + len(key) + 2:-1] + text[end:]
    return text[:name.start_mark.index] + lines[column:] + text[_end(text, node):]


def _put_settings(text: str, find: Callable[[str], yaml.Node], value: dict) -> str:
    """Writes what changed in the settings of a value; *find* gives its node in a text."""
    old = yaml.safe_load(yaml.serialize(find(text)))
    for part, new in value.items():
        if part not in old or not _same(old[part], new):
            text = _put(text, lambda t: _entries(find(t)), part, new, tuple(value))
    for part in old.keys() - value.keys():
        text = _take_out(text, _entries(find(text)), part)
    return text


def _put_items(text: str, find: Callable[[str], yaml.Node], value: list) -> str:
    """Writes the items of a list that changed, from the last to the first, so that those
    before it stay where they are; *find* gives the list's node in a text."""
    nodes = find(text).value
    old = yaml.safe_load(yaml.serialize(find(text)))
    starts = [_line_start(text, node.start_mark.index) for node in nodes]
    dash = text.index("-", starts[0]) - starts[0]
    if any(text[start:node.start_mark.index].strip() != "-"
           for start, node in zip(starts, nodes, strict=True)):
        raise ValueError("The items are not on lines of their own.")

    def lines(items: list) -> str:
        return textwrap.indent(_written(items, indented=_indented(text)), " " * dash)

    same = SequenceMatcher(None, [_written(o) for o in old], [_written(n) for n in value], False)
    for kind, i1, i2, j1, j2 in reversed(same.get_opcodes()):
        if kind == "equal":
            continue
        both = min(i2 - i1, j2 - j1)
        if j1 + both < j2:
            at = _end(text, nodes[i1 + both - 1]) if i1 + both else starts[0]
            text = _insert(text, lines(value[j1 + both:j2]), at)
        for index in reversed(range(i1 + both, i2)):
            text = text[:starts[index]] + text[_end(text, nodes[index]):]
        for index, new in reversed(list(zip(range(i1, i2), value[j1:j2], strict=False))):
            node = nodes[index]
            if isinstance(node, yaml.MappingNode) and not node.flow_style \
                    and isinstance(new, dict) and old[index].keys() == new.keys():
                text = _put_settings(text, lambda t, at=index: find(t).value[at], new)
            else:
                text = text[:starts[index]] + lines([new]) + text[_end(text, node):]
    return text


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
