"""What the forms share that write into ``backup_config.yml``: the task form
(``web.task_form``) and the form for the general settings
(``web.settings_form``).

The fields of a form are text: ``number()`` and ``join_location()`` turn them
into values of the configuration, ``split_location()`` turns one back.

``set_settings()`` writes settings at the top level of the file. It changes
only the lines of a setting that changed, so everything else stays as it was,
to the letter.
"""

import re

import yaml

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
# Settings at the top level of the file
# ----------------------------------------------------------------------------

def set_settings(text: str, values: dict, order: tuple[str, ...]) -> str:
    """The configuration with settings changed at its top level.

    A setting is written again only when its value differs from the one
    Mnemosynce reads in the file. A comment behind a setting stays when its
    value changes and goes when the setting is taken out; comments on lines of
    their own always stay.

    Args:
        text: The configuration as it is.
        values: Per setting its new value, a text, number or true or false;
            None takes the setting out. A setting that is not named here
            stays as it is.
        order: The settings in the order a file has them: a new one goes
            after the nearest one before it here that the file has.

    Returns:
        The configuration as it is to be written.

    Raises:
        yaml.YAMLError: When the text is not valid YAML; its ``problem_mark``
            has the line.
        ValueError: When the settings cannot be written into the text, such as
            one that is not made of settings, or has them between braces.
    """
    before = _settings(text)
    changes = {key: values[key] for key in order if key in values
               and (key in before if values[key] is None
                    else key not in before or not _same(before[key], values[key]))}
    for key, value in changes.items():
        text = _take_out(text, key) if value is None else _put(text, key, value, order)

    # What cannot be changed line by line, such as a value that another
    # setting refers to, is refused rather than written wrong
    wanted = {key: value for key, value in {**before, **changes}.items()
              if value is not None or key not in changes}
    try:
        written = _settings(text)
    except yaml.YAMLError as exc:
        raise ValueError("The settings cannot be written into the configuration.") from exc
    if written != wanted:
        raise ValueError("The settings cannot be written into the configuration.")
    return text


def _settings(text: str) -> dict:
    data = yaml.safe_load(text)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("The configuration is not a YAML mapping.")
    return data


def _same(one, other) -> bool:
    """Equal and of the same type: 1 is not true."""
    return type(one) is type(other) and one == other


def _entries(text: str) -> list[tuple]:
    """The key and value nodes at the top level, in the order of the file."""
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if root is None:
        return []
    if root.flow_style:
        raise ValueError("The settings are between braces.")
    return root.value


def _line_start(text: str, index: int) -> int:
    return text.rfind("\n", 0, index) + 1


def _end(text: str, node) -> int:
    """Where the lines of a value end: the start of the line after its last.
    The end of a list or mapping, as YAML gives it, is the start of what comes
    next, so blank lines and comments before that are not part of it."""
    end = node.end_mark.index
    if end > node.start_mark.index and end == _line_start(text, end):
        while end > node.start_mark.index:
            start = _line_start(text, end - 1)
            line = text[start:end].strip()
            if line and not line.startswith("#"):
                break
            end = start
        return end
    newline = text.find("\n", end)
    return len(text) if newline < 0 else newline + 1


def _take_out(text: str, key: str) -> str:
    for name, node in reversed(_entries(text)):
        if name.value == key:
            text = text[:_line_start(text, name.start_mark.index)] + text[_end(text, node):]
    return text


def _put(text: str, key: str, value, order: tuple[str, ...]) -> str:
    # PyYAML writes it, as PyYAML reads it: with quotes where a text would
    # otherwise be read as something else, such as "no"
    line = yaml.safe_dump({key: value}, allow_unicode=True, width=float("inf"))
    entries = _entries(text)
    for name, node in reversed(entries):   # the last one counts, when there are more
        if name.value == key:
            if isinstance(node, yaml.ScalarNode) and node.style not in ("|", ">"):
                start, end = node.start_mark.index, node.end_mark.index
                space = "" if text[start - 1:start].isspace() else " "
                return text[:start] + space + line[len(key) + 2:-1] + text[end:]
            return text[:_line_start(text, name.start_mark.index)] + line \
                + text[_end(text, node):]
    return _insert(text, line, _place(text, entries, key, order))


def _place(text: str, entries: list[tuple], key: str, order: tuple[str, ...]) -> int:
    """Where a new setting goes: after the nearest one before it in ``order``,
    otherwise before the first setting of the file."""
    there = {name.value: node for name, node in entries}
    for earlier in reversed(order[:order.index(key)]):
        if earlier in there:
            return _end(text, there[earlier])
    return _line_start(text, entries[0][0].start_mark.index) if entries else len(text)


def _insert(text: str, line: str, at: int) -> str:
    before = text[:at]
    return before + ("\n" if before and not before.endswith("\n") else "") + line + text[at:]
