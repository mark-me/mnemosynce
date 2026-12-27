"""Ready-made dump settings: ``before_backup`` as a database and its names.

Instead of a command, a task's ``before_backup`` can name a database the
recipes cover, with a few names::

    before_backup:
      postgres:
        container: app-db
        database: app

``dump_command(task)`` writes the recipe's command from them: the same dump
and options, written to a temporary name and renamed when it completed, in the
folder of ``dir_source``. The command holds no password: in a container the
dump uses the container's own environment, on the host the database's own
credentials file. ``dump_errors(task)`` checks the settings, and
``dump_excludes(task)`` gives what the backup leaves out by itself: an SQLite
database file within the source, with its ``-wal`` and ``-shm`` files.

These work on one database. ``before_backup`` can also be a list of databases
and commands: ``each_before(task)`` gives the task once for each, and
``list_errors(task)`` checks what they do to each other.
"""

import posixpath
import re
import shlex
from collections.abc import Callable

from .remote import remote

# The settings of each database: required, and optional
DATABASES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "postgres": (("database",), ("user", "container", "to")),
    "mariadb": ((), ("container", "database", "to")),
    "mysql": ((), ("container", "database", "to")),
    "sqlite": (("file",), ("to",)),
    "mongodb": (("container",), ("database", "to")),
    "redis": (("container",), ("to",)),
}

# A container, database or user name: what Docker and the databases take,
# without anything a shell or a file name could misread
_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
# Characters a path may not hold: the SQLite command quotes it in single quotes
_PATH_FORBIDDEN = ("'", "\n", "\r", "\0")


def is_dump_settings(before_backup) -> bool:
    """Whether a task's ``before_backup`` is dump settings rather than a command."""
    return isinstance(before_backup, dict)


def each_before(task: dict) -> list[dict]:
    """The task once for each thing its ``before_backup`` runs, in their order, each with
    that one as its ``before_backup``: one task when it is not a list, none without it."""
    if "before_backup" not in task:
        return []
    before = task["before_backup"]
    return [{**task, "before_backup": one} for one in before] if isinstance(before, list) \
        else [task]


def before_name(number: int | None) -> str:
    """What a message calls one of a task's ``before_backup``: with its *number* in a list."""
    return "before_backup" if number is None else f"before_backup number {number}"


def dump_name(before_backup) -> str:
    """What one of a list is, for a message: its database, such as ``postgres shop`` or
    ``sqlite app.db``, or ``a command``, which is not shown as it may hold a password."""
    if not is_dump_settings(before_backup):
        return "a command"
    kind, names = _settings({"before_backup": before_backup})
    name = names.get("database") or names.get("container") or posixpath.basename(names["file"])
    return f"{kind} {name}"


def source_dir(dir_source: str) -> str:
    """The folder of ``dir_source`` on the machine of the source, without the
    ``user@host:`` of a remote source and without a trailing slash."""
    if there := remote(dir_source):
        dir_source = there.path
    return dir_source.rstrip("/") or "/"


def dump_errors(task: dict, number: int | None = None) -> list[str]:
    """Check a task's dump settings, when its ``before_backup`` is a mapping.

    Args:
        task: The task, with one database as its ``before_backup``.
        number: Its number in the list it is from, for the messages.

    Returns:
        Human-readable errors; empty when the settings are valid, or when
        ``before_backup`` is not a mapping.
    """
    settings = task.get("before_backup")
    if not is_dump_settings(settings):
        return []
    prefix = f"Task '{task.get('name', '?')}': {before_name(number)}"
    if len(settings) != 1 or next(iter(settings)) not in DATABASES:
        return [f"{prefix} must be a command, or one of {', '.join(DATABASES)} with its settings."]
    kind, names = next(iter(settings.items()))
    if names is None:
        names = {}
    if not isinstance(names, dict):
        return [f"{prefix}: {kind} takes settings such as {_example(kind)}."]
    required, optional = DATABASES[kind]
    errors = []
    for key in names:
        if key not in required + optional:
            allowed = ", ".join(required + optional)
            errors.append(f"{prefix}: {kind} has no setting '{key}'; it takes {allowed}.")
    for key in required:
        if key not in names:
            errors.append(f"{prefix}: {kind} needs '{key}'.")
    if kind in ("mariadb", "mysql") and ("container" in names) == ("database" in names):
        errors.append(
            f"{prefix}: {kind} needs 'container' for a database in Docker, "
            f"or 'database' for one on the host, not both."
        )
    for key in ("container", "database", "user"):
        if key in names and not _is_name(names[key]):
            errors.append(
                f"{prefix}: {kind} {key} must be a name of letters, digits, '_', '.' and '-', "
                f"not '{names[key]}'."
            )
    if "file" in names and not _is_absolute_path(names["file"]):
        errors.append(f"{prefix}: sqlite file must be the database file's full path, such as "
                      f"/srv/app/app.db, without quotes.")
    if "to" in names and not _is_relative_path(names["to"]):
        errors.append(
            f"{prefix}: {kind} to must be a name or folder within dir_source, such as app.dump "
            f"or dumps/, not '{names['to']}'."
        )
    if kind == "sqlite" and any(c in str(task.get("dir_source", "")) for c in _PATH_FORBIDDEN):
        errors.append(f"{prefix}: sqlite needs a dir_source without quotes.")
    elif kind == "sqlite" and not errors and isinstance(task.get("dir_source"), str) \
            and posixpath.normpath(names["file"]) == dump_path(task):
        errors.append(f"{prefix}: sqlite to would write the copy over the database file itself.")
    return errors


def list_errors(task: dict) -> list[str]:
    """Check what the databases in a task's list of valid ``before_backup`` do to each
    other: a dump may not go where another one goes, or over the database file of another."""
    each = [(number, one, dump_path(one)) for number, one in enumerate(each_before(task), 1)
            if is_dump_settings(one["before_backup"])]
    errors = []
    for at, (number, one, path) in enumerate(each):
        prefix = f"Task '{task.get('name', '?')}': {before_name(number)}"
        for earlier, _one, other in each[:at]:
            # A dump is first written to its name with .tmp
            if path in (other, f"{other}.tmp") or other == f"{path}.tmp":
                errors.append(
                    f"{prefix} would write over the dump of number {earlier}, "
                    f"{posixpath.relpath(other, source_dir(task['dir_source']))}; set 'to' to "
                    f"another name or folder."
                )
                break
        for owner, other, _path in each:
            kind, names = _settings(other)
            if owner != number and kind == "sqlite" and posixpath.normpath(names["file"]) \
                    in (path, f"{path}.tmp"):
                errors.append(f"{prefix} would write over the database file of number {owner}; "
                              f"set 'to' to another name or folder.")
    return errors


def dump_path(task: dict) -> str:
    """Where the dump of a task with valid dump settings goes, on the
    machine of its source: ``to`` within the folder of ``dir_source``, or a
    name after the database."""
    kind, names = _settings(task)
    default = _default_name(kind, names)
    to = names.get("to")
    if not to:
        relative = default
    elif to.endswith("/"):
        relative = to + posixpath.basename(default)
    else:
        relative = to
    return posixpath.normpath(posixpath.join(source_dir(task["dir_source"]), relative))


def sqlite_copies(task: dict) -> list[str]:
    """The copies that a task makes with its settings for SQLite, each from ``dir_source``; not
    of settings that are not valid."""
    return [posixpath.relpath(dump_path(one), source_dir(one["dir_source"]))
            for one in each_before(task)
            if is_dump_settings(one["before_backup"]) and not dump_errors(one)
            and _settings(one)[0] == "sqlite"]


def dump_command(task: dict) -> str:
    """The command that makes the dump of a task with valid dump settings,
    for a POSIX shell on the machine of its source: the dump to a temporary
    name, renamed when it completed, with the folder made first. An SQLite
    file that is not there, or is empty, stops it before anything is made."""
    kind, names = _settings(task)
    target = dump_path(task)
    tmp = target + ".tmp"
    q_tmp, q_target = shlex.quote(tmp), shlex.quote(target)
    folder = posixpath.dirname(target)
    in_source = folder == source_dir(task["dir_source"])
    mkdir = "" if in_source else f"mkdir -p {shlex.quote(folder)} && "
    if kind == "sqlite":
        mkdir = _sqlite_is_there(names["file"]) + mkdir
        dump = _sqlite(names["file"], tmp)
    else:
        dump = f"{_DUMPS[kind](names)} > {q_tmp}"
    return f"{mkdir}{dump} && mv {q_tmp} {q_target}"


def dump_excludes(task: dict) -> list[str]:
    """What the backup of a task with valid dump settings leaves out by
    itself: for SQLite, the database file and its ``-wal`` and ``-shm``
    files when they lie within ``dir_source``, as rsync patterns from the
    source's root (``/app.db``), so a dump of the same name elsewhere stays in."""
    kind, names = _settings(task)
    if kind != "sqlite":
        return []
    root = source_dir(task["dir_source"])
    file = posixpath.normpath(names["file"])
    if root != "/" and not file.startswith(root + "/"):
        return []
    relative = "/" + file[len(root):].lstrip("/")
    return [rsync_literal(relative + suffix) for suffix in ("", "-wal", "-shm")]


# --- the commands, as the recipes give them ----------------------------------


def _postgres(names: dict) -> str:
    user = shlex.quote(names.get("user") or names["database"])
    database = shlex.quote(names["database"])
    if container := names.get("container"):
        return f"docker exec {shlex.quote(container)} pg_dump -U {user} -Fc {database}"
    return f"pg_dump -h localhost -U {user} -Fc {database}"


def _mysql_family(tool: str, extra: str, of_container: Callable[[str], str]):
    def command(names: dict) -> str:
        if container := names.get("container"):
            inner = (f'MYSQL_PWD="{of_container("PASSWORD")}" {tool} --single-transaction{extra} '
                     f'-u"{of_container("USER")}" "{of_container("DATABASE")}"')
            return f"docker exec {shlex.quote(container)} sh -c {shlex.quote(inner)}"
        return (f"{tool} -h 127.0.0.1 --single-transaction --no-tablespaces "
                f"{shlex.quote(names['database'])}")
    return command


def _mongodb(names: dict) -> str:
    database = f" --db {shlex.quote(names['database'])}" if names.get("database") else ""
    inner = (f"mongodump --quiet --archive --gzip{database} "
             '--username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" '
             "--authenticationDatabase admin")
    return f"docker exec {shlex.quote(names['container'])} sh -c {shlex.quote(inner)}"


def _redis(names: dict) -> str:
    inner = "redis-cli --rdb /tmp/dump.rdb > /dev/null && cat /tmp/dump.rdb && rm /tmp/dump.rdb"
    return f"docker exec {shlex.quote(names['container'])} sh -c {shlex.quote(inner)}"


_DUMPS = {
    "postgres": _postgres,
    # MariaDB's image takes the names of MySQL's too
    "mariadb": _mysql_family("mariadb-dump", "",
                             lambda name: f"${{MARIADB_{name}:-$MYSQL_{name}}}"),
    "mysql": _mysql_family("mysqldump", " --no-tablespaces", lambda name: f"$MYSQL_{name}"),
    "mongodb": _mongodb,
    "redis": _redis,
}


def _sqlite_is_there(file: str) -> str:
    """Fails when the database is not there: SQLite would make an empty one, and
    copy that. An empty file has no data either, and can be one made that way."""
    message = f"There is no SQLite database at {file}, or it is empty"
    return f"test -s {shlex.quote(file)} || {{ echo {shlex.quote(message)} >&2; exit 1; }} && "


def _sqlite(file: str, tmp: str) -> str:
    """sqlite3's ``.backup``, or Python's sqlite3 where the tool is missing.
    Neither path holds a quote (``dump_errors``)."""
    tool = f"sqlite3 {shlex.quote(file)} {shlex.quote(f'.backup {_sql_quote(tmp)}')}"
    code = (f"import sqlite3; sqlite3.connect({file!r}).backup(sqlite3.connect({tmp!r}))")
    python = f"python3 -c {shlex.quote(code)}"
    return f"if command -v sqlite3 > /dev/null; then {tool}; else {python}; fi"


# --- helpers -----------------------------------------------------------------


def _settings(task: dict) -> tuple[str, dict]:
    kind, names = next(iter(task["before_backup"].items()))
    return kind, names or {}


def _default_name(kind: str, names: dict) -> str:
    match kind:
        case "postgres":
            return f"{names['database']}.dump"
        case "mariadb" | "mysql":
            return f"{names.get('database') or names['container']}.sql"
        case "mongodb":
            return f"{names.get('database') or names['container']}.archive.gz"
        case "redis":
            return "dump.rdb"
        case "sqlite":
            return f"dumps/{posixpath.basename(names['file'])}"
    raise ValueError(kind)


def _example(kind: str) -> str:
    required, optional = DATABASES[kind]
    return "{" + ", ".join(f"{k}: …" for k in (required or optional[:1])) + "}"


def _is_name(value) -> bool:
    return isinstance(value, str) and bool(_NAME_RE.fullmatch(value))


def _is_absolute_path(value) -> bool:
    return (isinstance(value, str) and value.startswith("/") and len(value) > 1
            and not value.endswith("/") and not any(c in value for c in _PATH_FORBIDDEN))


def _is_relative_path(value) -> bool:
    if not isinstance(value, str) or not value.strip("/") or value.startswith("/"):
        return False
    if any(c in value for c in _PATH_FORBIDDEN):
        return False
    return all(part not in ("", ".", "..") for part in value.rstrip("/").split("/"))


def _sql_quote(path: str) -> str:
    return f"'{path}'"


def rsync_literal(pattern: str) -> str:
    """*pattern* with rsync's wildcard characters escaped, so it matches only
    the file of that name. Without a wildcard in it, rsync takes a backslash
    as it is, so there is nothing to escape then."""
    if not re.search(r"[*?\[]", pattern):
        return pattern
    return re.sub(r"([*?\[\]\\])", r"\\\1", pattern)
