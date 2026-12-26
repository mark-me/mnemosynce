"""Look in the source of a task for databases and apps whose files cannot just be copied.

``look(task, stores)`` only reads. It asks rsync for the list of the source, with what the
task leaves out, so it sees what a backup would copy, on this machine and over SSH alike; rsync
is on both already. Only the folders and the files that tell something are listed, ``DEPTH``
folders deep. A second command, ``SCRIPT``, reads the first bytes of the files that can be SQLite
databases, and asks Docker which container uses which folder. Of a container's settings it takes
only the ones in ``_SETTINGS``, by name: a password is never asked for.

It ends within ``TIME_LIMIT`` and says what it did not see: ``Look.in_time`` and ``Look.unread``.
"""

import fnmatch
import json
import posixpath
import re
import shlex
import subprocess
import tempfile
import time
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from .backup_task import SSH_OPTIONS, task_excludes, what_went_wrong
from .dumps import dump_errors, dump_path, each_before, is_dump_settings, source_dir
from .remote import remote, why_not_used
from .stop import StopSignal

#: How many seconds a look may take, and what of it is kept for ``SCRIPT``
TIME_LIMIT = 10
_FOR_SCRIPT = 3

#: How many folders deep a database or app is found
DEPTH = 4

#: The most files whose first bytes are read
_MOST_FILES = 300


@dataclass(frozen=True)
class _Kind:
    """What says that a database or an app is in a folder: all of ``files``, from there; one that
    ends in a slash is a folder. ``one_of`` is for a kind that any of them says."""

    files: tuple[str, ...]
    #: What the name of its image has in it
    images: tuple[str, ...]
    one_of: bool = False
    #: The databases that belong to it, as patterns from its folder
    parts: tuple[str, ...] = ()
    #: Where the image of a database keeps its data
    data: tuple[str, ...] = ()
    #: What a command that makes its dump or export has in it, besides the container's name
    command: tuple[str, ...] = ()


# An app goes before its parts, and MariaDB, which has MySQL's files too, before MySQL
KINDS: dict[str, _Kind] = {
    "home-assistant": _Kind((".HA_VERSION", ".storage/"), ("home-assistant", "homeassistant"),
                            parts=("home-assistant_v2*.db",), command=("home-assistant_v2",)),
    "vaultwarden": _Kind(("db.sqlite3", "rsa_key.pem"), ("vaultwarden",),
                         parts=("db.sqlite3", "db_*.sqlite3", "backup.sqlite3"),
                         command=("vaultwarden", "db.sqlite3")),
    "immich": _Kind(("upload/.immich", "backups/.immich"), ("immich-server",)),
    "nextcloud": _Kind(("occ", "config/config.php"), ("nextcloud",), command=("nextcloud", "occ")),
    "paperless-ngx": _Kind(("media/documents/originals/",), ("paperless",),
                           parts=("data/db.sqlite3",), command=("document_exporter",)),
    "forgejo": _Kind(("gitea/conf/app.ini",), ("forgejo", "gitea"), parts=("gitea/*.db",),
                     command=("forgejo dump", "gitea dump")),
    "postgres": _Kind(("PG_VERSION", "global/pg_control"),
                      ("postgres", "postgis", "pgvector", "timescale"),
                      data=("/var/lib/postgresql", "/var/lib/postgresql/data"),
                      command=("pg_dump",)),
    "mariadb": _Kind(("ibdata1", "mysql/", "aria_log_control"), ("mariadb",),
                     data=("/var/lib/mysql",), command=("mariadb-dump", "mysqldump")),
    "mysql": _Kind(("ibdata1", "mysql/"), ("mysql", "percona"), data=("/var/lib/mysql",),
                   command=("mysqldump",)),
    "mongodb": _Kind(("WiredTiger", "storage.bson"), ("mongo",), data=("/data/db",),
                     command=("mongodump",)),
    "redis": _Kind(("dump.rdb", "appendonlydir/"), ("redis", "valkey"), one_of=True,
                   data=("/data",), command=("redis-cli",)),
}
#: The names an SQLite database can have; its first bytes say whether it is one
_SQLITE_NAMES = ("*.db", "*.db3", "*.sqlite", "*.sqlite3", "*.s3db", "*.sl3")
_SAME_FAMILY = {"mysql": "mariadb"}

#: The settings of a container that are read: names, and nothing that is secret
_SETTINGS = ("POSTGRES_DB", "POSTGRES_USER", "MARIADB_DATABASE", "MARIADB_USER",
             "MYSQL_DATABASE", "MYSQL_USER", "MONGO_INITDB_ROOT_USERNAME")

_FORMAT = (
    "container {{json .Name}}\nimage {{json .Config.Image}}\n"
    "{{range .Mounts}}mount {{json .Source}} {{json .Destination}}\n{{end}}"
    '{{range .Config.Env}}{{$name := index (split . "=") 0}}{{if or '
    + " ".join(f'(eq $name "{name}")' for name in _SETTINGS)
    + "}}setting {{json .}}\n{{end}}{{end}}"
)

#: Run with sh on the machine of the source: the source, and the files that can be SQLite
SCRIPT = f"""
cd "$1" 2>/dev/null && printf 'root %s\\n' "$(pwd -P)"
shift
number=0
for file; do
    number=$((number + 1))
    if ! [ -r "$file" ]; then
        echo "unread $number"
    elif [ "$(head -c 15 "$file" 2>/dev/null)" = "SQLite format 3" ]; then
        echo "sqlite $number"
    fi
done
if ! command -v docker >/dev/null 2>&1; then
    echo "docker none"
elif ids=$(docker ps -q 2>/dev/null </dev/null); then
    echo "docker yes"
    [ -z "$ids" ] || docker inspect --format {shlex.quote(_FORMAT)} $ids 2>/dev/null </dev/null
else
    case $(docker ps -q 2>&1 </dev/null) in
        *"permission denied"*) echo "docker refused" ;;
        *) echo "docker off" ;;
    esac
fi
"""


@dataclass(frozen=True)
class Container:
    """A running container that uses the folder of a database or an app."""

    name: str
    image: str
    #: Where its folders are on the machine, and in the container
    mounts: tuple[tuple[str, str], ...] = ()
    #: Of its settings, the names of the database and its user
    settings: dict[str, str] = field(default_factory=dict, hash=False)


@dataclass(frozen=True)
class Found:
    """A database or an app in the source."""

    #: One of ``KINDS``, or ``sqlite``
    kind: str
    #: Its folder from the source, "" for the source itself; for ``sqlite`` its file
    path: str
    container: Container | None = None
    #: The databases that belong to an app, from the source
    parts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Look:
    """What a look in a source found, and what it did not see."""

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


def look(task: dict, stores: Iterable[str] = (), ssh_config: Path | None = None,
         stop: StopSignal | None = None, time_limit: float = TIME_LIMIT) -> Look:
    """Look in the source of a task for databases and apps.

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
    listing = _list(source, task_excludes(task, stores), ssh_config, stop,
                    time_limit - min(_FOR_SCRIPT, time_limit / 2))
    if listing.error:
        return Look([], in_time=listing.in_time, error=listing.error)

    files = [path for path in sorted(listing.files, key=lambda path: (path.count("/"), path))
             if _is_near(posixpath.dirname(path)) and
             any(fnmatch.fnmatchcase(posixpath.basename(path), name) for name in _SQLITE_NAMES)]
    answer = _ask(source, files[:_MOST_FILES], ssh_config, stop, max(ends - time.monotonic(), 1))
    found = _by_files(listing)
    unread = [path for path in listing.unread if _is_near(path)]
    found += _behind(unread, answer, found)
    found = [_whole(replace(one, container=_container_of(one, answer)), answer) for one in found]
    # What is in the folder of a database is not looked at any further
    unread = [path for path in unread + answer.unread
              if not any(KINDS[one.kind].data and _in(path, one.path) for one in found)]
    found += [Found("sqlite", path) for path in answer.sqlite]
    found = [one for one in _apps_first(found) if not _is_arranged(one, task)]
    found.sort(key=lambda one: (one.path.count("/"), one.path))
    return Look(found, in_time=listing.in_time and answer.in_time and len(files) <= _MOST_FILES,
                unread=unread, docker=answer.docker, root=answer.root)


def _without_errors(task: dict) -> dict:
    """The task with only what is right of its ``before_backup``, which can be half typed."""
    before = [one["before_backup"] for one in each_before(task)]
    right = [one for one in before
             if (is_dump_settings(one) and not dump_errors({**task, "before_backup": one}))
             or (isinstance(one, str) and one.strip())]
    return {**task, "before_backup": right}


# --- the list of the source ---------------------------------------------------


@dataclass
class _Listing:
    files: set[str] = field(default_factory=set)
    folders: set[str] = field(default_factory=set)
    unread: list[str] = field(default_factory=list)
    in_time: bool = True
    error: str | None = None


# drwxr-xr-x          4,096 2026/12/26 17:00:00 the name
_ENTRY_RE = re.compile(r"([-d])\S{9,} +[\d,.]+ \d{4}/\d\d/\d\d \d\d:\d\d:\d\d (.+)")
_UNREAD_RE = re.compile(r'rsync: .*opendir "(.*)" failed: Permission denied')


def _rules() -> list[str]:
    """The rsync rules after the task's own, of which the first that fits counts: down to
    ``DEPTH`` folders, there only the folders that tell something, and only the files that do."""
    signs = {sign for kind in KINDS.values() for sign in kind.files}
    deeper = set()
    for sign in signs:
        folders = sign.rstrip("/").split("/") if sign.endswith("/") else sign.split("/")[:-1]
        deeper |= {"/".join(folders[:n]) for n in range(1, len(folders) + 1)}
    deepest = "/*" * DEPTH
    most = max(folder.count("/") for folder in deeper) + 2
    return [
        *(f"--include={deepest}/{folder}/" for folder in sorted(deeper)),
        *(f"--exclude={deepest}{'/*' * more}/" for more in range(1, most + 1)),
        "--include=*/",
        *(f"--include={sign}" for sign in sorted(signs) if not sign.endswith("/")),
        *(f"--include={name}" for name in _SQLITE_NAMES),
        "--exclude=*",
    ]


def _list(source: str, excludes: list[str], ssh_config: Path | None, stop: StopSignal,
          timeout: float) -> _Listing:
    """The folders and the files that tell something, as rsync would copy them."""
    listing = _Listing()
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".lst") as file:
        file.write("\n".join(map(str, excludes)))
        file.flush()
        cmd = ["rsync", "-r", "--list-only", "-8", "--outbuf=L", f"--exclude-from={file.name}",
               *_rules()]
        if remote(source):
            cmd += ["-e", _rsync_ssh(ssh_config)]
        cmd.append(source.rstrip("/") + "/")
        try:
            result = stop.run(cmd, text=True, errors="surrogateescape", timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            result = subprocess.CompletedProcess(cmd, 0, exc.stdout or "", exc.stderr or "")
            listing.in_time = False
        except OSError as exc:
            listing.error = f"rsync could not be started: {exc}"
            return listing
    stop.check()
    lines = result.stdout.splitlines()
    if not listing.in_time and not result.stdout.endswith("\n"):
        lines = lines[:-1]  # cut off in the middle
    for line in lines:
        if match := _ENTRY_RE.fullmatch(line):
            path = re.sub(r"\\#([0-7]{3})", lambda code: chr(int(code[1], 8)), match[2])
            (listing.folders if match[1] == "d" else listing.files).add("" if path == "." else path)
    if not listing.folders:
        listing.error = (what_went_wrong(result) if listing.in_time
                         else f"no answer within {timeout:g} seconds")
        return listing
    # rsync names them in full, and the source as it is on that machine
    there = [match[1] for match in map(_UNREAD_RE.match, result.stderr.splitlines()) if match]
    root = source_dir(source)
    for path in there:
        rest = [folder for folder in listing.folders
                if path == posixpath.normpath(posixpath.join(root, folder))
                or (not root.startswith("/") and folder and path.endswith(f"/{folder}"))]
        listing.unread += rest[:1]
    listing.unread.sort()
    return listing


def _rsync_ssh(ssh_config: Path | None) -> str:
    """The ssh command for rsync's ``-e``, which splits it on spaces and knows quotes, but no
    backslashes."""
    cmd = " ".join(["ssh", *SSH_OPTIONS])
    if ssh_config is None:
        return cmd
    quote = '"' if "'" in str(ssh_config) else "'"
    return f"{cmd} -F {quote}{ssh_config}{quote}"


# --- what the machine says ----------------------------------------------------


@dataclass
class _Answer:
    root: str = ""
    sqlite: list[str] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)
    docker: str = ""
    containers: list[Container] = field(default_factory=list)
    in_time: bool = True


def _ask(source: str, files: list[str], ssh_config: Path | None, stop: StopSignal,
         timeout: float) -> _Answer:
    """Run ``SCRIPT`` on the machine of the source."""
    args = " ".join(shlex.quote(arg) for arg in (source_dir(source), *(f"./{f}" for f in files)))
    if there := remote(source):
        config = ["-F", str(ssh_config)] if ssh_config else []
        cmd = ["ssh", *config, *SSH_OPTIONS, there.login, f"sh -s -- {args}"]
    else:
        cmd = ["sh", "-c", f"sh -s -- {args}"]
    in_time = True
    try:
        output = stop.run(cmd, input=SCRIPT, text=True, errors="surrogateescape",
                          timeout=timeout).stdout
    except subprocess.TimeoutExpired as exc:
        output, in_time = exc.stdout or "", False
    except OSError:
        output = ""
    stop.check()
    answer = _read_answer(output, files)
    answer.in_time = in_time
    return answer


def _read_answer(output: str, files: list[str]) -> _Answer:
    """What ``SCRIPT`` printed."""
    answer = _Answer()
    for line in output.splitlines():
        word, _space, rest = line.partition(" ")
        try:
            if word == "root":
                answer.root = rest
            elif word in ("sqlite", "unread"):
                getattr(answer, word).append(files[int(rest) - 1])
            elif word == "docker":
                answer.docker = rest
            elif word == "container":
                answer.containers.append(Container(json.loads(rest).lstrip("/"), ""))
            elif word == "image":
                answer.containers[-1] = replace(answer.containers[-1], image=json.loads(rest))
            elif word == "mount":
                there, end = json.JSONDecoder().raw_decode(rest)
                mount = (there, json.loads(rest[end:]))
                last = answer.containers[-1]
                answer.containers[-1] = replace(last, mounts=(*last.mounts, mount))
            elif word == "setting":
                name, _is, value = json.loads(rest).partition("=")
                if name in _SETTINGS:
                    answer.containers[-1].settings[name] = value
        except (ValueError, IndexError):
            continue  # cut off, or not from the script
    return answer


# --- what it is ---------------------------------------------------------------


def _is_near(folder: str) -> bool:
    return not folder or folder.count("/") < DEPTH


def _in(path: str, folder: str) -> bool:
    return not folder or path == folder or path.startswith(f"{folder}/")


def _by_files(listing: _Listing) -> list[Found]:
    """The databases and apps that the files say are there."""
    there = listing.files | {f"{folder}/" for folder in listing.folders}
    found: dict[str, Found] = {}
    for name, kind in KINDS.items():
        folders = [{path[:-len(sign)].rstrip("/") for path in there
                    if path == sign or path.endswith(f"/{sign}")} for sign in kind.files]
        for folder in set.union(*folders) if kind.one_of else set.intersection(*folders):
            if _is_near(folder):
                found.setdefault(folder, Found(name, folder))
    return list(found.values())


def _fits(container: Container, kind: str) -> bool:
    """Whether the image of a container is that of a database or an app, by its name."""
    image = container.image.lower().partition("@")[0]
    if ":" in posixpath.basename(image):
        image = image.rpartition(":")[0]
    return any(name in image for name in KINDS[kind].images)


def _behind(unread: list[str], answer: _Answer, by_files: list[Found]) -> list[Found]:
    """The databases in folders that may not be read, or not whole, by the containers that use
    them; not the ones that were found by their files."""
    found = []
    for container in answer.containers:
        for there, inside in container.mounts:
            path = posixpath.relpath(there, answer.root) if answer.root else ".."
            path = "" if path == "." else path
            if path == ".." or path.startswith("../") or \
                    not any(_in(path, folder) or _in(folder, path) for folder in unread):
                continue
            kind = next((name for name, kind in KINDS.items()
                         if inside.rstrip("/") in kind.data and _fits(container, name)), None)
            if kind and not any(_in(one.path, path) for one in by_files + found):
                found.append(Found(kind, path))
    return found


def _container_of(one: Found, answer: _Answer) -> Container | None:
    """The running container that uses a folder: one with an image of that kind, the closest
    first, or else the only one that has exactly this folder."""
    if not answer.root:
        return None
    folder = posixpath.normpath(posixpath.join(answer.root, one.path))
    near, exact = [], []
    for container in answer.containers:
        for there, _inside in container.mounts:
            if there == folder:
                exact.append(container)
            if _fits(container, one.kind) and (_in(folder, there.rstrip("/")) or
                                               _in(there, folder.rstrip("/"))):
                near.append((abs(len(there) - len(folder)), container.name, container))
    if near:
        return min(near, key=lambda entry: entry[:2])[2]
    return exact[0] if len({container.name for container in exact}) == 1 else None


def _whole(one: Found, answer: _Answer) -> Found:
    """A database with the folder that its container keeps the data in as its own, which can be
    above the one with the files, such as ``db`` for ``db/18/docker``."""
    if one.container and KINDS[one.kind].data:
        for there, inside in one.container.mounts:
            path = posixpath.relpath(there, answer.root)
            path = "" if path == "." else path
            if inside.rstrip("/") in KINDS[one.kind].data and _in(one.path, path):
                return replace(one, path=path)
    return one


def _apps_first(found: list[Found]) -> list[Found]:
    """Without the databases that belong to an app that was found, which are its parts."""
    apps = {one: [] for one in found if one.kind != "sqlite" and not KINDS[one.kind].data}
    rest = []
    for one in found:
        if one in apps:
            continue
        for app, parts in apps.items():
            if any(fnmatch.fnmatchcase(one.path, posixpath.join(app.path, part))
                   for part in KINDS[app.kind].parts) or (
                    app.kind == "immich" and one.container and "immich" in one.container.image):
                parts.append(one.path)
                break
        else:
            rest.append(one)
    return [replace(app, parts=tuple(sorted(parts))) for app, parts in apps.items()] + rest


# --- what the task does already -----------------------------------------------


def _is_arranged(one: Found, task: dict) -> bool:
    """Whether the task makes a dump of it already, or it is a dump the task made."""
    root = source_dir(task["dir_source"])
    for item in each_before(task):
        before = item["before_backup"]
        if isinstance(before, str):
            if _makes(before, one):
                return True
            continue
        kind, names = next(iter(before.items()))
        names = names or {}
        dump = posixpath.relpath(dump_path(item), root)
        if dump in (one.path, posixpath.join(one.path, "dump.rdb")):
            return True
        if _SAME_FAMILY.get(kind, kind) == _SAME_FAMILY.get(one.kind, one.kind) != "sqlite" and (
                one.container is None or names.get("container") == one.container.name):
            return True
    return False


def _makes(command: str, one: Found) -> bool:
    """Whether a command of one's own seems to make a dump of it."""
    if one.kind != "sqlite" and not KINDS[one.kind].data:
        return any(word in command for word in KINDS[one.kind].command)
    if one.kind == "sqlite":
        words = (posixpath.basename(one.path),)
    elif one.container:
        words = (one.container.name,)
    else:
        words = KINDS[one.kind].command
    return any(re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", command) for word in words)
