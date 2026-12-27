"""One look in the source of a task, for everything that is looked for: the databases and apps of
``recognise.py`` and the large ones of ``virtual_disks.py``. They share one list of rsync and one
login on the machine, see ``look_in_source.py``.

``look(task, stores)`` only reads. It ends within ``TIME_LIMIT`` and says what it did not see:
``Look.in_time`` and ``Look.unread``.
"""

import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .backup_task import task_excludes
from .dumps import dump_errors, each_before, is_dump_settings
from .look_in_source import FOR_SCRIPT, MOST_FILES, TIME_LIMIT, ask, list_source, rules, script
from .recognise import (
    BEGINNINGS,
    DOCKER,
    SIGNS,
    SQLITE_NAMES,
    Found,
    can_be_sqlite,
    databases,
)
from .remote import why_not_used
from .stop import StopSignal
from .virtual_disks import DISK_BEGINNINGS, DISK_NAMES, VirtualDisk, can_be_disks, virtual_disks

#: Run with sh on the machine of the source
SCRIPT = script({**BEGINNINGS, **DISK_BEGINNINGS}, DOCKER)


@dataclass(frozen=True)
class Look:
    """What a look in a source found, and what it did not see."""

    #: The databases and apps
    found: list[Found]
    #: Whether it was done in time
    in_time: bool = True
    #: The folders and files it may not read, from the source
    unread: list[str] = field(default_factory=list)
    #: Why the source could not be looked in at all
    error: str | None = None
    #: ``yes``, ``none`` without Docker, ``refused`` when the login may not use it, ``off`` when
    #: it does not answer, "" when it was not asked
    docker: str = ""
    #: The full path of the source on its machine
    root: str = ""
    #: The large virtual disks
    disks: list[VirtualDisk] = field(default_factory=list)


def look(task: dict, stores: Iterable[str] = (), ssh_config: Path | None = None,
         stop: StopSignal | None = None, time_limit: float = TIME_LIMIT) -> Look:
    """Look in the source of a task.

    Args:
        task: The task; it may be half filled in, but for its ``dir_source``.
        stores: The local and the remote store, which are left out when they lie in the source.
        ssh_config: The SSH config that reaches the other machine.
        stop: Ends the look when it is asked to stop.
        time_limit: How many seconds it may take.

    Raises:
        backup_server.stop.Stopped: It was asked to stop.
    """
    source = task["dir_source"]
    if why := why_not_used(source):
        return Look([], error=why)
    stop = stop or StopSignal()
    ends = time.monotonic() + time_limit
    task = _without_errors(task)
    listing = list_source(source, task_excludes(task, stores),
                          rules(SIGNS, (*SQLITE_NAMES, *DISK_NAMES)), ssh_config, stop,
                          time_limit - min(FOR_SCRIPT, time_limit / 2))
    if listing.error:
        return Look([], in_time=listing.in_time, error=listing.error)
    files = can_be_disks(listing) + can_be_sqlite(listing)
    answer = ask(source, files[:MOST_FILES], SCRIPT, ssh_config, stop,
                 max(ends - time.monotonic(), 1))
    seen = databases(listing, answer, task)
    return Look(seen.found, in_time=listing.in_time and answer.in_time and len(files) <= MOST_FILES,
                unread=seen.unread, docker=seen.docker, root=answer.root,
                disks=virtual_disks(listing, answer))


def _without_errors(task: dict) -> dict:
    """The task with only what is right of its ``before_backup``, which can be half typed."""
    before = [one["before_backup"] for one in each_before(task)]
    right = [one for one in before
             if (is_dump_settings(one) and not dump_errors({**task, "before_backup": one}))
             or (isinstance(one, str) and one.strip())]
    return {**task, "before_backup": right}
