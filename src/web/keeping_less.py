"""What a change of the configuration makes the next backups remove.

A save that keeps fewer snapshots removes nothing by itself: the next backup of the task does,
from both stores, and nothing brings them back. ``removed()`` says per task which ones, for the
question before the save (``web.config_forms.to_confirm``).
"""

import hashlib
import json
from datetime import date
from pathlib import Path

from backup_server import pins
from backup_server.retention import kept_by, policy_of
from web.config_file import task_named, tasks_of
from web.i18n import ngettext
from web.snapshot_browser import snapshots


def removed(now: dict, then: dict, today: date | None = None) -> list[dict]:
    """The snapshots that go by *then* and not by *now*, as of today.

    Args:
        now: The configuration as it is.
        then: The configuration as it would be saved.
        today: The day to count from; today by default.

    Returns:
        ``task`` and its ``snapshots``, oldest first, for each task that loses any; a
        pinned one does not go. Of a task that is not in *now*, every snapshot that no rule
        keeps: no backup removes them now.
    """
    store = then.get("dir_backup_local")
    if not isinstance(store, str) or not store:
        return []
    found = []
    for task in tasks_of(then):
        name = task.get("name")
        if not isinstance(name, str) or not name:
            continue
        folder = Path(store) / name
        try:
            pinned = pins.read(folder)
        except pins.PinsError:
            pinned = {}
        names = [n for n in snapshots(folder) if n not in pinned]
        goes = _not_kept(names, then, task, today)
        if before := task_named(now, name):
            goes -= _not_kept(names, now, before, today)
        if goes:
            found.append({"task": name, "snapshots": sorted(goes)})
    return found


def _not_kept(names: list[str], config: dict, task: dict, today: date | None) -> set[str]:
    return {name for name, rules in kept_by(names, policy_of(config, task), today).items()
            if not rules}


def fingerprint(found: list[dict]) -> str:
    """What stands for these snapshots in a form, so a confirmation counts for them only."""
    return hashlib.sha256(json.dumps(found).encode()).hexdigest()[:16]


def notes(found: list[dict]) -> list[str]:
    """What a form says about it as it is typed."""
    return [ngettext(
        "%(task)s: the next backup removes %(num)s snapshot. You see which before it is saved.",
        "%(task)s: the next backup removes %(num)s snapshots. You see which before it is saved.",
        len(one["snapshots"]), task=one["task"]) for one in found]
