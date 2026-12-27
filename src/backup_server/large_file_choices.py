"""Which large files of a task to ask about: leave it out, or keep it.

``large_files.py`` finds them in the snapshots and ``virtual_disks.py`` in the source. Not every
one is a question: the task can leave it out by now, make it as a dump, or have it in its
``keep_large_files``, and the files of a database have ``proposals.py``. Nothing here changes the
backup: ``keep_large_files`` only says what not to ask again.
"""

import posixpath
import re
from collections.abc import Iterable
from pathlib import Path

from .backup_task import task_excludes
from .config_file import text_list
from .dumps import dump_errors, dump_path, each_before, is_dump_settings, rsync_literal, source_dir
from .large_files import ChangingFile
from .look_in_source import list_source, only_these
from .recognise import is_of_database
from .stop import StopSignal
from .virtual_disks import VirtualDisk

#: How many seconds rsync may take to say which files the task leaves out
_TIME_LIMIT = 5


def to_leave_out(path: str) -> str:
    """The pattern for ``excludes`` that leaves out this file of the source, and no other."""
    pattern = f"/{rsync_literal(path)}"
    # A pattern is a line of a form, which loses the space at its end
    return f"{pattern[:-1]}[ ]" if pattern.endswith(" ") else pattern


def is_kept(path: str, task: dict) -> bool:
    """Whether the task says to keep the file, and not to ask about it."""
    return path.strip() in (str(kept).strip() for kept in text_list(task.get("keep_large_files")))


def ask_about_disks(task: dict, disks: Iterable[VirtualDisk]) -> list[VirtualDisk]:
    """The virtual disks that a look found in the source of *task* and that are a question. What
    the task leaves out is not in a look."""
    return [disk for disk in disks if not _is_settled(disk.path, task)]


def ask_about_changing(task: dict, files: Iterable[ChangingFile], snapshot: Path,
                       stores: Iterable[str] = ()) -> list[ChangingFile]:
    """The files that keep changing and that are a question.

    Args:
        task: The task as it is to be saved, which can be half filled in.
        files: What ``LogDB.changing_files()`` has of the task.
        snapshot: The folder of its newest snapshot.
        stores: The local and the remote store.
    """
    files = [file for file in files if not _is_settled(file.path, task)]
    if not files:
        return []
    # rsync itself says what the patterns of the task leave out, of these files alone
    there = list_source(str(snapshot), task_excludes(_with_right_dumps(task), stores),
                        only_these([file.path for file in files]), None, StopSignal(), _TIME_LIMIT)
    return [file for file in files if (there.error or file.path in there.files)
            and not is_of_database(snapshot, file.path)]


def _with_right_dumps(task: dict) -> dict:
    return {**task, "before_backup": [
        one["before_backup"] for one in each_before(task)
        if is_dump_settings(one["before_backup"]) and not dump_errors(one)]}


def _is_settled(path: str, task: dict) -> bool:
    """Whether the task keeps the file, or it is a dump that the task makes."""
    if is_kept(path, task):
        return True
    for one in each_before(task):
        before = one["before_backup"]
        if isinstance(before, str):
            # A command of one's own that names the file
            name = re.escape(posixpath.basename(path))
            if re.search(rf"(?<![\w.-]){name}(?![\w-])", before):
                return True
        elif is_dump_settings(before) and not dump_errors(one) and \
                posixpath.relpath(dump_path(one), source_dir(task["dir_source"])) == path:
            return True
    return False
