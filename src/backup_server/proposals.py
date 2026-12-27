"""What to do about a database or an app in a source: a dump or a command before the backup, and
what to leave out, from the recipes of the user guide.

``propose(look, task)`` gives a ``Proposal`` for each that ``look.look()`` found, for the
task form to show and to fill in. ``tests/test_proposals.py`` keeps the commands and the
patterns here the same as in the guide.
"""

import posixpath
from dataclasses import dataclass, field

from .dumps import DATABASES, dump_errors, dump_path, each_before, is_dump_settings, rsync_literal
from .look import Look
from .recognise import KINDS, Found
from .remote import remote

# The page of the user guide with the recipe of each
RECIPES = {
    "postgres": "postgresql", "mariadb": "mysql-mariadb", "mysql": "mysql-mariadb",
    "sqlite": "sqlite", "mongodb": "mongodb", "redis": "redis",
    **{kind: kind for kind in ("home-assistant", "vaultwarden", "immich", "nextcloud",
                               "paperless-ngx", "forgejo")},
}

# The recipes of the apps: the container's name in it, and the command with {} for it
COMMANDS = {
    "home-assistant": ("homeassistant", (
        "docker exec {0} test -s /config/home-assistant_v2.db && docker exec {0} python3 -c "
        "\"import sqlite3; sqlite3.connect('/config/home-assistant_v2.db').backup("
        "sqlite3.connect('/config/home-assistant_v2.backup.db.tmp'))\" && docker exec {0} mv "
        "/config/home-assistant_v2.backup.db.tmp /config/home-assistant_v2.backup.db")),
    "vaultwarden": ("vaultwarden", (
        "docker exec {0} sh -c '/vaultwarden backup > /dev/null && cd /data && "
        'f=$(ls -t db_*.sqlite3 | head -n 1) && mv "$f" backup.sqlite3\'')),
}

# What the recipe of an app leaves out, from the folder of the app
LEAVE_OUT = {
    "home-assistant": ("home-assistant_v2.db", "home-assistant_v2.db-wal",
                       "home-assistant_v2.db-shm", "home-assistant.log*", ".ha_run.lock"),
    "vaultwarden": ("db.sqlite3", "db.sqlite3-wal", "db.sqlite3-shm", "db_*.sqlite3",
                    "icon_cache/", "tmp/"),
    "immich": ("thumbs/", "encoded-video/"),
    "nextcloud": ("data/appdata_*/preview/", "data/nextcloud.log"),
}

# Why there is nothing to fill in before the backup, or what to know about it
OWN_DUMPS = "own_dumps"          # the app makes dumps by itself: run the task after that
SCRIPT = "script"                # the dump takes a script on that machine
EXPORT = "export"                # the recipe backs up an export of the app, from another folder
THIS_SERVER = "this_server"      # no Docker here: give the source as a login on this server
DATA_FOLDER = "data_folder"      # the source is the data folder: no place for a dump
NO_USER = "no_user"              # the container has no user of the database in its settings
NO_NAME = "no_name"              # a name or path that the settings do not take
CACHE = "cache"                  # a Redis used as a cache needs no dump
CHECK_CONTAINER = "container"    # the container is not known: its name is that of the recipe


@dataclass(frozen=True)
class Proposal:
    """What to do about one database or app."""

    found: Found
    #: The page of its recipe in the user guide
    recipe: str
    #: What goes into ``before_backup``: dump settings, a command, or None
    before: dict | str | None = None
    #: The patterns to leave out
    excludes: tuple[str, ...] = ()
    #: The settings of the dump that it could not find out
    missing: tuple[str, ...] = ()
    #: One of the reasons above
    note: str | None = None

    @property
    def usable(self) -> bool:
        """Whether there is something to fill in."""
        return bool(self.before or self.excludes)


@dataclass
class _Task:
    """What the proposals look at of the task, and the dumps there are by now."""

    source: str
    excludes: set[str]
    before: list
    #: Docker can be used where the commands run
    docker: bool
    root: str
    dumps: set[str] = field(default_factory=set)


def propose(look: Look, task: dict) -> list[Proposal]:
    """The proposals for what a look found in the source of *task*, without what the task does
    already."""
    source = task["dir_source"]
    excludes = task.get("excludes") or []
    items = each_before(task)
    about = _Task(source, {str(e).strip("/") for e in
                           (excludes if isinstance(excludes, list) else [excludes])},
                  [one["before_backup"] for one in items if one["before_backup"]],
                  bool(remote(source)) or look.docker == "yes", look.root)
    about.dumps = {dump_path(one) for one in items
                   if is_dump_settings(one["before_backup"]) and not dump_errors(one)}
    return [one for one in (_propose(found, about) for found in look.found) if one]


def _propose(one: Found, about: _Task) -> Proposal | None:
    if one.kind == "sqlite":
        return _sqlite(one, about)
    return _database(one, about) if KINDS[one.kind].data else _app(one, about)


# --- the databases --------------------------------------------------------------


def _database(one: Found, about: _Task) -> Proposal:
    recipe = RECIPES[one.kind]
    if not about.docker:
        return Proposal(one, recipe, note=THIS_SERVER)
    if not one.path:
        return Proposal(one, recipe, note=DATA_FOLDER)
    names, note = {}, CACHE if one.kind == "redis" else None
    if one.container:
        names["container"] = one.container.name
        settings = one.container.settings
        if one.kind == "postgres":
            # The defaults of the image
            user = settings.get("POSTGRES_USER") or "postgres"
            names["database"] = settings.get("POSTGRES_DB") or user
            if user != names["database"]:
                names["user"] = user
        elif not _has_user(one.kind, settings):
            return Proposal(one, recipe, note=NO_USER)
    missing = tuple(name for name in ("container", "database")
                    if name not in names and (name == "container" or one.kind == "postgres"))
    before = _with_own_name(one, {**names, "to": "dumps/"}, missing, about)
    if before is None:
        return Proposal(one, recipe, note=NO_NAME)
    return Proposal(one, recipe, before, (_from_root(one.path) + "/",), missing, note)


def _has_user(kind: str, settings: dict) -> bool:
    """Whether the dump finds a user in the container, whose password it then uses."""
    if kind == "mongodb":
        return "MONGO_INITDB_ROOT_USERNAME" in settings
    if kind == "redis":
        return True
    tools = ("MARIADB", "MYSQL") if kind == "mariadb" else ("MYSQL",)
    return all(any(settings.get(f"{tool}_{name}") for tool in tools)
               for name in ("USER", "DATABASE"))


def _sqlite(one: Found, about: _Task) -> Proposal:
    file = posixpath.join(about.root, one.path)
    excludes: tuple[str, ...] = ()
    there = remote(about.source)
    written = there.path if there else about.source
    if written.startswith("/"):
        file = posixpath.join(written, one.path)
    else:
        # From the home folder: the dump settings do not see that the file lies in the source
        excludes = tuple(_from_root(one.path) + end for end in ("", "-wal", "-shm"))
    before = _with_own_name(one, {"file": file}, (), about)
    if before is None:
        return Proposal(one, RECIPES["sqlite"], note=NO_NAME)
    return Proposal(one, RECIPES["sqlite"], before, excludes)


def _with_own_name(one: Found, names: dict, missing: tuple[str, ...],
                   about: _Task) -> dict | None:
    """The dump settings, with a folder of its own for a dump whose name another one has; None
    when the settings do not take a name or path."""
    filled = {**names, **dict.fromkeys(missing, "x")}
    folder = one.path if one.kind != "sqlite" else posixpath.dirname(one.path)
    for to in (names.get("to"), f"dumps/{folder}/"):
        settings = {**filled, "to": to} if to else filled
        task = {"dir_source": about.source, "before_backup": {one.kind: settings}}
        if dump_errors(task):
            return None
        path = dump_path(task)
        if path not in about.dumps:
            about.dumps.add(path)
            order = sum(DATABASES[one.kind], ())
            return {one.kind: {name: settings[name] for name in order
                               if name in settings and name not in missing}}
    return None


# --- the apps -------------------------------------------------------------------


def _app(one: Found, about: _Task) -> Proposal | None:
    recipe = RECIPES[one.kind]
    if one.kind in ("paperless-ngx", "forgejo"):
        return Proposal(one, recipe, note=EXPORT)
    prefix = f"{_from_root(one.path)}/" if one.path else "/"
    excludes = [prefix + name for name in LEAVE_OUT[one.kind]]
    if one.kind == "immich":
        # Its database is in the dumps it makes
        excludes += [_from_root(part) + "/" for part in one.parts]
    left = tuple(e for e in excludes if not _is_left_out(e, about))
    if one.kind == "immich":
        return Proposal(one, recipe, excludes=left, note=OWN_DUMPS) if left else None
    if one.kind == "nextcloud":
        return Proposal(one, recipe, excludes=left, note=SCRIPT) if left or not about.before \
            else None
    if not one.parts:
        return None  # its data is in another database, or its own is left out
    if not about.docker:
        return Proposal(one, recipe, note=THIS_SERVER)
    example, command = COMMANDS[one.kind]
    name = one.container.name if one.container else example
    return Proposal(one, recipe, command.format(name), left,
                    note=None if one.container else CHECK_CONTAINER)


def _is_left_out(pattern: str, about: _Task) -> bool:
    return pattern.strip("/") in about.excludes or \
        posixpath.basename(pattern.strip("/")) in about.excludes


def _from_root(path: str) -> str:
    """A path in the source as an rsync pattern that fits only that one."""
    return f"/{rsync_literal(path)}"
