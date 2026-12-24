"""What a run wrote down, in the language of the page.

The engine knows no languages: it writes English to the database and the log, such as why a
step did not run and how a check ended. ``stored()`` recognizes such a message by the texts
below and gives it in the language of the page. What it does not recognize stays as it is,
such as what rsync or SSH said, and a message of an older version.

A text here is the engine's, word for word, with ``%(name)s`` for what differs each time; what
may stand there is in ``_VALUES``. ``tests/test_stored_messages.py`` has the engine make its
messages, and fails when one is no longer recognized.
"""

import re
from functools import cache

from web.i18n import _, language, ngettext, number


def N_(text: str) -> str:  # noqa: N802 - the name gettext uses for a text translated later
    return text


_TEXTS = (
    # Why a step has no result (backup_server.stop, .database and .backup_task)
    N_("Stopped during this step"),
    N_("Not run: the run was stopped"),
    N_("Not counted: the run was stopped"),
    N_("Interrupted: Mnemosynce stopped during this step"),
    N_("Not run: the run was interrupted"),
    N_("Interrupted: Mnemosynce stopped during the restore"),
    N_("Interrupted: Mnemosynce stopped during the check"),
    N_("Previous step failed"),
    N_("No new snapshot to count"),
    N_("Another run of task '%(task)s' is in progress"),
    N_("Source or local destination not reachable (source: %(source)s, dest: %(dest)s)"),
    N_("Remote destination not reachable: %(dest)s"),
    N_("Cannot reach host '%(host)s': no answer to ping and no SSH connection as '%(user)s'"),
    N_("Cannot reach host '%(host)s': no answer to ping and no SSH connection as '%(user)s': "
       "%(error)s"),
    N_("Host '%(host)s' answers ping, but SSH as '%(user)s' failed"),
    N_("Host '%(host)s' answers ping, but SSH as '%(user)s' failed: %(error)s"),
    # The space of a task (backup_server.space)
    N_("Could not count the space on %(host)s: %(error)s"),
    N_("Could not count %(figure)s: %(error)s"),
    N_("Could not read the count: %(error)s"),
    # A check (backup_server.check)
    N_("Snapshot %(snapshot)s of %(task)s is not in the local store."),
    N_("Snapshot %(snapshot)s was not sent to the remote store completely yet, so it was not "
       "checked: a sync that succeeds sends it."),
    N_("The check was stopped before it started."),
    N_("The check was stopped after %(files)s; %(found)s."),
    N_("rsync stopped with exit code %(code)s after %(files)s: %(error)s. %(found)s."),
    N_("The check stopped on an error: %(error)s"),
    N_("The same as on the remote store: %(files)s, %(size)s read on both sides"),
    N_("%(found)s with the remote store; %(files)s, %(size)s read"),
    N_("The same as the source: %(files)s, %(size)s read on both sides"),
    N_("Against the source: %(damaged)s; %(files)s, %(size)s read"),
    N_("Against the source: %(damaged)s; %(count)s changed, added or removed since the backup; "
       "%(files)s, %(size)s read"),
    N_("A run of task '%(task)s' is going, from the command line: nothing was checked. "
       "Try again when it has finished."),
    # A restore (backup_server.restore)
    N_("Restored %(files)s to %(target)s on %(where)s"),
    N_("Restored %(files)s to %(target)s on %(where)s; %(same)s"),
    N_("Restored %(files)s to %(target)s on %(where)s; the current version is now %(aside)s"),
    N_("Restored %(files)s to %(target)s on %(where)s; %(same)s; the current version is now "
       "%(aside)s"),
    N_("Could not make the folder %(folder)s on %(where)s: %(error)s. Nothing was restored."),
    N_("Could not move the current version aside or make the folder %(folder)s on %(where)s: "
       "%(error)s. Nothing was restored."),
    N_("Could not reach %(where)s to check %(target)s: %(error)s. Nothing was changed."),
    N_("%(folder)s on %(where)s is a file, where the restore needs a folder. Nothing was "
       "changed."),
    N_("%(target)s on %(where)s is a folder, and the snapshot has a file there: keep the "
       "current version beside it to restore it. Nothing was changed."),
    N_("%(target)s on %(where)s is not a folder, and the snapshot has a folder there: keep the "
       "current version beside it to restore it. Nothing was changed."),
    N_("%(folder)s is on a file system mounted read-only, so Mnemosynce cannot write there (in "
       "Docker, a volume ending in :ro). Nothing was changed."),
    N_("Cannot write to %(folder)s on %(where)s: the file system is read-only, or %(user)s may "
       "not write there. Nothing was changed."),
    N_("rsync stopped with exit code %(code)s after %(files)s, at %(target)s: %(error)s. What it "
       "wrote stays."),
    N_("rsync stopped with exit code %(code)s after %(files)s: %(error)s. What it wrote stays."),
    N_("The restore stopped on an error: %(error)s"),
    N_("A run of task '%(task)s' is going, from the command line: nothing was restored. "
       "Try again when it has finished."),
    # What the progress view calls a run (web.scheduler and web.monthly_check)
    N_("all tasks"),
    N_("Restore of %(target)s (%(snapshot)s) to %(task)s"),
    N_("Check of %(snapshot)s of %(task)s against the remote store"),
    N_("Check of %(snapshot)s of %(task)s against the source"),
    N_("Monthly check of %(tasks)s against the remote store"),
)

# What a value in a message is, where it is not just anything
_VALUES = {
    "aside": r"/.+",
    "code": r"-?\d+",
    "count": r"\d+",
    "damaged": r"no damaged file|\d+ damaged files?",
    "figure": r"[^:]+",
    "files": r"[\d,]+ files?",
    "found": r"[Nn]o difference found so far|\d+ differences?: [^;.]+",
    "same": r"[^;]+ the same already",
    "size": r"[\d,.]+ (?:bytes|kB|MB|GB|TB)",
    "snapshot": r"\d{4}-\d\d-\d\d",
    "tasks": r"\d+ tasks?",
    "where": r"this machine|[^\s;]+",
}


def _amount(text: str) -> int:
    return int(re.sub(r"\D", "", text))


def _files(text: str) -> str:
    return ngettext("%(count)s file", "%(count)s files", _amount(text),
                    count=number(_amount(text)))


def _size(text: str) -> str:
    amount, unit = text.split(" ")
    value = float(amount.replace(",", ""))
    if unit == "bytes":
        return ngettext("%(count)s byte", "%(count)s bytes", int(value), count=number(value))
    return f"{number(value, 1)} {unit}"


def _damaged(text: str) -> str:
    if text.startswith("no"):
        return _("no damaged file")
    return ngettext("%(count)s damaged file", "%(count)s damaged files", _amount(text),
                    count=number(_amount(text)))


def _found(text: str) -> str:
    """The differences a check found: how many in all, and of each kind."""
    if text[:2].lower() == "no":
        return _("no difference found so far") if text[0] == "n" \
            else _("No difference found so far")
    total, kinds, listed = re.fullmatch(
        r"(\d+) differences?: (.+?)(?: \(the first (\d+) listed\))?", text).groups()
    words = {"missing": _("%(count)s missing"), "extra": _("%(count)s extra"),
             "different": _("%(count)s different"), "damaged": _("%(count)s damaged"),
             "changed": _("%(count)s changed"), "added": _("%(count)s added"),
             "removed": _("%(count)s removed")}
    each = []
    for part in kinds.split(", "):
        count, _space, kind = part.partition(" ")
        each.append(words[kind] % {"count": number(int(count))})
    found = ngettext("%(count)s difference: %(kinds)s", "%(count)s differences: %(kinds)s",
                     int(total), count=number(int(total)), kinds=", ".join(each))
    return found + (" " + _("(the first %(count)s listed)", count=number(int(listed)))
                    if listed else "")


def _same(text: str) -> str:
    if text == "it was the same already":
        return _("it was the same already")
    if text == "all were the same already":
        return _("all were the same already")
    return ngettext("%(count)s of them was the same already",
                    "%(count)s of them were the same already", _amount(text),
                    count=number(_amount(text)))


def _figure(text: str) -> str:
    return {"the task folder": _("the task folder"),
            "the size and free space of the file system":
            _("the size and free space of the file system"),
            "the space the task takes": _("the space the task takes"),
            "what each snapshot added": _("what each snapshot added"),
            "the size as full copies": _("the size as full copies"),
            "what deleting a snapshot would free": _("what deleting a snapshot would free"),
            }.get(text, text)


def _tasks(text: str) -> str:
    return ngettext("%(count)s task", "%(count)s tasks", _amount(text),
                    count=number(_amount(text)))


def _where(text: str) -> str:
    return _("this machine") if text == "this machine" else text


def _error(text: str) -> str:
    return _("no reason given") if text == "no reason given" else text


_SHOWN = {"count": lambda text: number(int(text)), "damaged": _damaged, "error": _error,
          "figure": _figure, "files": _files, "found": _found, "same": _same, "size": _size,
          "tasks": _tasks, "where": _where}


@cache
def _patterns() -> list[tuple[str, re.Pattern]]:
    """Each text with what recognizes it. The one with the most words of its own goes first,
    as a value can be anything, also the rest of a longer text."""
    found = []
    for text in _TEXTS:
        parts = re.split(r"%\((\w+)\)s", text)
        pattern = "".join(
            f"(?P<{part}>{_VALUES.get(part, '.+?')})" if i % 2 else re.escape(part)
            for i, part in enumerate(parts))
        found.append((len("".join(parts[::2])), text, re.compile(pattern, re.DOTALL)))
    found.sort(key=lambda entry: -entry[0])
    return [(text, pattern) for _length, text, pattern in found]


def recognized(message: str) -> tuple[str, dict[str, str]] | None:
    """Which text *message* is made from, with the values in it; None when it is not known."""
    for text, pattern in _patterns():
        if match := pattern.fullmatch(message):
            return text, match.groupdict()
    return None


def stored(message: str | None) -> str:
    """A message from the database in the language of the page."""
    if not message or language() == "en" or not (known := recognized(message)):
        return message or ""
    text, values = known
    shown = {name: _SHOWN[name](value) if name in _SHOWN else value
             for name, value in values.items()}
    return _(text) % shown if shown else _(text)


def run_shown(snapshot: dict) -> dict:
    """The state of a run (``RunState.snapshot``) with its name in the language of the page."""
    return {**snapshot, "task_name": stored(snapshot["task_name"]) or None}


def step_name(name: str) -> str:
    """A step of a run, as the history shows it."""
    return {"backup": _("backup"), "retention": _("retention"), "sync": _("sync"),
            "space": _("space"), "restore": _("restore"), "check": _("check")}.get(name, name)
