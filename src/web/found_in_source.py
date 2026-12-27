"""What was found in the source of a task, for a page: the databases and apps in it with what to
do about them, and the large files that keep changing, in the language of the page.

``backup_server.look`` looks and ``backup_server.proposals`` says what to do; the texts are here,
and those of the large files in ``web.large_in_source``. ``look_in(task)`` gives what
``static/js/look_in_source.js`` shows on the task form.
"""

from pathlib import Path

from flask import current_app

from backup_server import proposals
from backup_server.config_file import text_list
from backup_server.look import Look, look
from backup_server.proposals import Proposal, propose
from backup_server.remote import remote
from web.config_file import read_config
from web.docs import docs_url
from web.i18n import _, language, ngettext
from web.large_in_source import SHOWN as LARGE_SHOWN
from web.large_in_source import as_disks, in_snapshots
from web.messages import stored
from web.task_form import before_fields

#: The most databases and apps that a page shows
SHOWN = 10

#: The most folders that it names as not read
_UNREAD_SHOWN = 3

NAMES = {
    "postgres": "PostgreSQL", "mariadb": "MariaDB", "mysql": "MySQL", "mongodb": "MongoDB",
    "redis": "Redis", "sqlite": "SQLite", "home-assistant": "Home Assistant",
    "vaultwarden": "Vaultwarden", "immich": "Immich", "nextcloud": "Nextcloud",
    "paperless-ngx": "Paperless-ngx", "forgejo": "Forgejo / Gitea",
}


def known_of(task: dict, saved_as: str | None) -> list[dict]:
    """What is known of a task without a look in its source: the large files that its snapshots
    keep again and again. ``look_in()`` gives these too."""
    return (in_snapshots(task, saved_as) or [])[:LARGE_SHOWN]


def look_in(task: dict, saved_as: str | None = None) -> dict | None:
    """Look in the source of a task, which can be half filled in; None without a source that can
    be looked in. *saved_as* is its name in the configuration, whose snapshots say which large
    files keep changing.

    Returns:
        ``found``, a list for the page (see ``_shown``); ``more``, how many it does not show, as
        a text or ""; ``says``, a line about the look as a whole; ``unseen``, the lines about
        what it did not see; ``nothing``, whether it saw everything and found nothing; and
        ``failed``, whether it could not look at all, which ``says`` then has.
    """
    source = task.get("dir_source") or ""
    if not (remote(source) or source.startswith("/")):
        return None
    config = read_config(current_app)
    ssh_config = Path(current_app.config["SSH_CONFIG_PATH"])
    result = look(task, [str(config[store]) for store in ("dir_backup_local", "dir_backup_remote")
                         if config.get(store)], ssh_config if ssh_config.exists() else None)
    large = in_snapshots(task, saved_as)
    if large is None:
        large = as_disks(task, result.disks)
    if result.error:
        return {"found": large[:LARGE_SHOWN], "more": _more(len(large) - LARGE_SHOWN),
                "unseen": [], "nothing": False, "failed": True, "says": _(
                    "Could not look in the source: %(error)s", error=stored(result.error))}
    found = propose(result, {**task, "excludes": text_list(task.get("excludes"))})
    unseen = _unseen(result)
    return {
        "found": large[:LARGE_SHOWN] + [_shown(one, result) for one in found[:SHOWN]],
        "more": _more(max(len(large) - LARGE_SHOWN, 0) + max(len(found) - SHOWN, 0)),
        "says": "" if found or large else _(
            "No database, app or large changing file found that needs something."),
        "unseen": unseen,
        "nothing": not found and not large and not unseen,
        "failed": False,
    }


def _more(count: int) -> str:
    return ngettext("And %(num)s more.", "And %(num)s more.", count) if count > 0 else ""


def _unseen(result: Look) -> list[str]:
    lines = []
    if not result.in_time:
        lines.append(_("It did not look everywhere: the time was up."))
    if result.unread:
        names = ", ".join(path or "/" for path in result.unread[:_UNREAD_SHOWN])
        if len(result.unread) > _UNREAD_SHOWN:
            names += ", …"
        lines.append(_("It did not look everywhere: it may not read %(folders)s.", folders=names))
    return lines


def _shown(one: Proposal, result: Look) -> dict:
    """One proposal for the page: ``kind``, ``database`` or ``large``, ``title``, ``text``,
    ``details`` (each a label and a value), ``link`` with ``link_text``, and ``actions``, the
    buttons. Each of those has a ``label``, what it fills in, and ``done``, what it says then.
    It fills in ``before``, the fields of a block with ``missing``, the field to go to;
    ``excludes``; or ``keep``, the large files to keep."""
    name = NAMES[one.found.kind]
    link = docs_url(f"user/databases/{one.recipe}")
    how = _("How this works")
    actions = []
    if one.usable:
        actions = [{
            "label": _("Use this"),
            "done": _("Filled in below. Look at it, and save the task to keep it."),
            "before": before_fields(one.before) if one.before else None,
            "excludes": list(one.excludes),
            "missing": f"dump_{one.missing[0]}" if one.missing else ""}]
    return {
        "kind": "database",
        "title": _("%(name)s in %(path)s", name=name, path=one.found.path) if one.found.path
        else _("%(name)s: the source itself", name=name),
        "text": " ".join(_texts(one, result)),
        "details": _details(one),
        "link": link,
        "link_text": how if language() == "en" else _("%(title)s (in English)", title=how),
        "actions": actions,
    }


def _texts(one: Proposal, result: Look) -> list[str]:
    """What it says about one: why the files are not enough, and what to do or to know."""
    kind, texts = one.found.kind, []
    if kind != "immich":
        texts.append(_("A copy of these files while it runs may not work after a restore."))
    texts += {
        proposals.OWN_DUMPS: [_(
            "It makes a dump of its database by itself, every night at 02:00 unless you changed "
            "that. Run this task after it, and leave out what it can make again.")],
        proposals.SCRIPT: [_(
            "Its database takes a script on that machine, which is in the guide.")],
        proposals.EXPORT: [_(
            "It makes an export of itself, and a task backs up that folder: the guide has it.")],
        proposals.THIS_SERVER: [_(
            "Mnemosynce runs without Docker and database tools on this server, so it cannot make "
            "the dump here. Give the source as a folder on another machine, with a login on this "
            "same server.")],
        proposals.DATA_FOLDER: [_(
            "The source is its data folder, which has no place for a dump. Make a folder for the "
            "dumps, and use that as the source.")],
        proposals.NO_USER: [_(
            "Its container has no user and database of its own in its settings, which the dump "
            "needs: the guide has the command to adapt.")],
        proposals.NO_NAME: [_(
            "Its name or folder has a character that the settings do not take: the guide has the "
            "command to adapt.")],
        proposals.CACHE: [_("A Redis that is only a cache needs no dump.")],
    }.get(one.note, [])
    if one.before and one.note != proposals.CHECK_CONTAINER:
        texts.append(_("Mnemosynce can make a consistent copy before each backup, and leave the "
                       "files themselves out."))
    if one.note == proposals.CHECK_CONTAINER:
        texts.append(_("Mnemosynce can make a consistent copy before each backup. The name of the "
                       "container in the command is an example: change it to yours."))
    if one.before and kind != "sqlite" and one.found.container is None:
        texts.append(_no_container(result))
    return texts


def _no_container(result: Look) -> str:
    return {
        "refused": _("The name of its container is not known, as this login may not use Docker. "
                     "The dump needs that right, which is as much as root on that machine."),
        "none": _("There is no Docker on that machine for this login: without a container, the "
                  "dump runs on the machine itself."),
    }.get(result.docker, _("No running container was found that uses this folder."))


def _details(one: Proposal) -> list[dict]:
    details = []
    if isinstance(one.before, dict):
        names = next(iter(one.before.values()))
        labels = {"container": _("Container"), "database": _("Database"), "user": _("User"),
                  "to": _("Dump to")}
        details = [{"label": label, "value": names[name]} for name, label in labels.items()
                   if name in names]
        if one.found.kind == "sqlite" and "to" not in names:
            details.append({"label": labels["to"], "value": "dumps/"})
    if one.excludes:
        details.append({"label": _("Leave out"), "value": "  ".join(one.excludes)})
    return details
