"""The large files of a task to ask about, for a page: what each of them costs, and the choice to
leave it out or keep it, in the language of the page.

``backup_server.large_file_choices`` says which files are a question; the texts are here. An item
has the shape that ``web.found_in_source`` gives a database, next to which it is shown.
"""

from pathlib import Path

from flask import current_app

from backup_server.database import LogDB
from backup_server.large_file_choices import ask_about_changing, ask_about_disks, to_leave_out
from backup_server.large_files import FEWEST_SNAPSHOTS, ChangingFile
from backup_server.virtual_disks import VirtualDisk
from web.config_file import read_config, task_named
from web.dashboard_data import format_bytes
from web.docs import docs_url
from web.i18n import _
from web.snapshot_browser import snapshots

#: The most that a page shows
SHOWN = 10


def in_snapshots(task: dict, saved_as: str | None) -> list[dict] | None:
    """The files that the snapshots of a task keep again and again, the ones that take the most
    first; None when there are too few snapshots of its source to say.

    Args:
        task: The task as it is to be saved, which can be half filled in.
        saved_as: The name that it has in the configuration, None for a new one.
    """
    config = read_config(current_app)
    saved = task_named(config, saved_as) if saved_as else None
    store = config.get("dir_backup_local")
    if not saved or not store or _source(saved) != _source(task):
        return None
    task_dir = Path(str(store)) / str(saved["name"])
    names = snapshots(task_dir)
    db = Path(current_app.config["DB_PATH"])
    if len(names) < FEWEST_SNAPSHOTS or not db.exists():
        return None
    with LogDB(str(db)) as log_db:
        files = log_db.changing_files(str(saved["name"]))
    stores = [str(config[one]) for one in ("dir_backup_local", "dir_backup_remote")
              if config.get(one)]
    return [_changing(one) for one in ask_about_changing(task, files, task_dir / names[0], stores)]


def as_disks(task: dict, disks: list[VirtualDisk]) -> list[dict]:
    """The same for the virtual disks in a source that has too few snapshots to say."""
    return [_disk(one) for one in ask_about_disks(task, disks)]


def _source(task: dict) -> str:
    return str(task.get("dir_source") or "").rstrip("/")


def _changing(one: ChangingFile) -> dict:
    return _item(one.path, _("%(path)s is kept again and again", path=one.path), _(
        "It takes %(size)s, and changed in %(changed)s of the last %(compared)s snapshots. Its "
        "copies take %(copies)s on the local store, and as much on the remote store.",
        size=format_bytes(one.size), changed=one.changed, compared=one.compared,
        copies=format_bytes(one.copies)))


def _disk(one: VirtualDisk) -> dict:
    return _item(one.path, _("%(path)s is a virtual disk", path=one.path), _(
        "It is %(size)s, and probably changes every day. Each snapshot then keeps it as a whole: "
        "%(week)s in a week, on each store.",
        size=format_bytes(one.size), week=format_bytes(7 * one.size)))


def _item(path: str, title: str, text: str) -> dict:
    return {
        "kind": "large",
        "title": title,
        "text": " ".join([text, _(
            "Do you want to leave it out? There is then no backup of this file. Snapshots that "
            "have it keep it until they are removed.")]),
        "details": [],
        "link": docs_url("user/large-files", "what-you-can-do"),
        "link_text": _("What else you can do"),
        "actions": [
            {"label": _("Leave it out"), "excludes": [to_leave_out(path)],
             "done": _("Left out once you save the task: there is then no backup of this file.")},
            {"label": _("Keep it"), "keep": [path],
             "done": _("Kept once you save the task, and not asked again.")},
        ],
    }
