"""What the backup of a task leaves out: what its settings say, and what goes without saying.

``locations`` knows which stores lie in the source, and ``dumps`` which files a dump makes a copy
of. Who looks in a source or a snapshot leaves out the same as the backup.
"""

from collections.abc import Iterable

from .config_file import text_list
from .dumps import dump_excludes, each_before, is_dump_settings
from .locations import store_excludes


def task_excludes(task: dict, stores: Iterable[str]) -> list[str]:
    """What the backup of a task with valid dump settings leaves out: its ``excludes``, the
    *stores* that lie in its source, and the SQLite files it makes a copy of."""
    excludes = list(text_list(task.get("excludes")))
    by_itself = store_excludes(task["dir_source"], list(stores))
    for one in each_before(task):
        if is_dump_settings(one["before_backup"]):
            by_itself += dump_excludes(one)
    return excludes + [e for e in dict.fromkeys(by_itself) if e not in excludes]
