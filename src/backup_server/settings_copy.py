"""The encrypted copy of the settings on the remote store: what a new server needs, for when this
one is lost.

It is an export (``export_file``), made after each run and after a change of the configuration. A
person chooses a recovery password in the web UI (``choose``); from then on ``make`` needs only
the key that was made from it. The key is in ``FILE`` in the data folder, which only Mnemosynce
can read, and which is not in an export. The password itself is nowhere.

The copy arrives whole or not at all. rsync sends it as a file with another name, with the login,
key and bandwidth of the sync, and only when all of it is there it gets its own name. The copy
before it stays, as ``….previous.export``. Each server has a name of its own in that of its file,
so two servers can use one remote store.
"""

import base64
import contextlib
import fcntl
import hmac
import json
import logging
import re
import secrets
import socket
import sqlite3
import subprocess
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from config.files import write_whole
from config.version import app_version

from .backup_task import what_went_wrong
from .config_file import sync_bandwidth_limit
from .export_file import Key, collect, derive, encrypt, make_key
from .remote import remote, why_not_used
from .restore import rsync_ssh_command
from .shell import run_script
from .stop import Stopped, StopSignal
from .store_marker import MARKER

logger = logging.getLogger(__name__)

#: The file in the data folder with the key and how the last copy went
FILE = "settings_copy.json"
#: How many seconds the remote store may take to answer
ANSWER_LIMIT = 60
#: How many seconds nothing may be sent, such as to a machine that went off
STALL_LIMIT = 120
#: What a container is called when nobody gave it a name: that says nothing of the server
_CONTAINER_RE = re.compile(r"[0-9a-f]{12}")

# Both run in the store ($1). The last line says how it went, as a login can say something of
# its own first
_LOOK = f"""
if ! [ -e "$1/{MARKER}" ]; then echo missing; else echo ready; fi
"""
# $2 is what was sent, with $3 bytes; $4 the copy, $5 the one before it, and $6 what to do with
# that: "keep" it, or "replace" it as it opens with a password that is no longer used.
_PUT = """
cd -- "$1" || exit 1
[ "$(wc -c < "./$2")" -eq "$3" ] || { echo "only a part of it arrived" >&2; exit 1; }
if [ "$6" = keep ] && [ -f "./$4" ]; then
    rm -f -- "./$5"
    ln -- "./$4" "./$5" 2>/dev/null || cp -- "./$4" "./$5" || exit 1
fi
mv -f -- "./$2" "./$4" || exit 1
if [ "$6" = replace ]; then rm -f -- "./$5"; fi
echo done
"""


@dataclass(frozen=True)
class Kept:
    """What is kept of the copy between two of them."""

    key: Key
    #: The name of the server, and what makes it differ from another of that name
    server: str
    number: str
    #: The last copy that arrived: when (a Unix time), to which store and how many bytes
    made: float | None = None
    store: str | None = None
    size: int | None = None
    #: Why the last try failed, one of ``backup_server.messages``; None when it went well
    error: str | None = None
    #: Whether the copies there are of an earlier password, until the next copy arrives
    replaces: bool = False

    @property
    def name(self) -> str:
        """The name of the file on the remote store."""
        return f"mnemosynce-{self.server}-{self.number}.export"

    @property
    def previous(self) -> str:
        """The name of the copy before it."""
        return f"mnemosynce-{self.server}-{self.number}.previous.export"


@dataclass(frozen=True)
class Server:
    """Where the files of this server are."""

    config: Path
    ssh_dir: Path
    db: Path

    @property
    def data(self) -> Path:
        """The data folder."""
        return self.db.parent


class NoAnswer(Exception):
    """The remote store did not say what was asked; the text says why."""


class CopyFailed(Exception):
    """There is no new copy; the text says why, and is one of ``backup_server.messages``."""


# --- what is kept -----------------------------------------------------------------------------


def load(data: Path) -> Kept | None:
    """What is kept in the data folder; None when no password was chosen, or it cannot be read."""
    try:
        found = json.loads((data / FILE).read_text(encoding="utf-8"))
        if found == _WITHOUT:
            return None
        key = Key(base64.b64decode(found["key"]), base64.b64decode(found["salt"]), found["kdf"])
        return Kept(key, **{name: found[name] for name in _FIELDS})
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # Not what is in it: that is the key
        logger.error("%s cannot be read (%s), so there is no copy of the settings on the remote "
                     "store: choose a recovery password again", data / FILE, type(exc).__name__)
        return None


# What the file has instead when a person wants no copy
_WITHOUT = {"without": True}
_FIELDS = ("server", "number", "made", "store", "size", "error", "replaces")


def _save(data: Path, kept: Kept) -> None:
    text = json.dumps({
        "key": base64.b64encode(kept.key.key).decode(),
        "salt": base64.b64encode(kept.key.salt).decode(),
        "kdf": kept.key.kdf,
        **{name: getattr(kept, name) for name in _FIELDS},
    }, indent=2)
    write_whole(data / FILE, text.encode())


@contextlib.contextmanager
def one_at_a_time(data: Path, what: str) -> Iterator[None]:
    """One at a time, also between the web UI and a run from the command line."""
    with open(data / f".settings_copy.{what}.lock", "w", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def server_name() -> str:
    """The name of this server; empty in a container without a name of its own."""
    name = _clean(socket.gethostname().partition(".")[0])
    return "" if _CONTAINER_RE.fullmatch(name) else name


def _clean(name: str) -> str:
    """*name* as it can be in the name of a file, on any machine."""
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()[:40].strip("-")


def choose(data: Path, password: str, server: str = "") -> Kept:
    """Choose a recovery password, the first one or a new one; the next copy uses it.

    Args:
        data: The data folder.
        password: The password, of which only the key is kept.
        server: The name of the server in that of the file, for the first password. After that
            the file keeps its name, so that there is one of each server.

    Raises:
        export_file.ExportError: The password is too short.
    """
    key = make_key(password)
    with one_at_a_time(data, "file"):
        before = load(data)
        if before:
            kept = replace(before, key=key, error=None,
                           replaces=before.replaces or before.made is not None)
        else:
            kept = Kept(key, _clean(server) or server_name() or "server", secrets.token_hex(2))
        _save(data, kept)
    logger.info("A recovery password was chosen for the copy of the settings, %s", kept.name)
    return kept


def opens(kept: Kept, password: str) -> bool:
    """Whether *password* is the one that was chosen."""
    return hmac.compare_digest(derive(password, kept.key.salt, kept.key.kdf), kept.key.key)


def do_without(data: Path) -> None:
    """Remember that a person wants no copy. Choosing a password later undoes it; a password that
    was chosen already stays."""
    with one_at_a_time(data, "file"):
        if load(data) is None:
            write_whole(data / FILE, json.dumps(_WITHOUT).encode())


def is_without(data: Path) -> bool:
    """Whether a person wants no copy."""
    try:
        return json.loads((data / FILE).read_text(encoding="utf-8")) == _WITHOUT
    except (OSError, ValueError):
        return False


# --- making the copy ----------------------------------------------------------------------------


def make(server: Server, backup: dict, stop: StopSignal | None = None) -> str | None:
    """Make the copy, when a recovery password was chosen.

    Args:
        server: Where the files are that go in it.
        backup: The configuration, for the remote store and its bandwidth limit.
        stop: Ends it when it is asked to stop; the copy that was there stays.

    Returns:
        Why there is no new copy, or None: it arrived, was stopped, or no password was chosen.
    """
    if load(server.data) is None:
        return None
    with one_at_a_time(server.data, "send"):
        kept = load(server.data)
        store = str(backup.get("dir_backup_remote") or "")
        if kept is None or not store:
            return None
        try:
            size = _send(server, backup, store, kept, stop or StopSignal())
        except Stopped:
            logger.info("The copy of the settings was stopped")
            return None
        except CopyFailed as exc:
            logger.error("No new copy of the settings: %s", exc)
            _ended(server.data, kept, error=str(exc))
            return str(exc)
        logger.info("Copied the settings to %s in %s", kept.name, store)
        _ended(server.data, kept, made=time.time(), store=store, size=size, error=None,
               replaces=False)
        return None


def _ended(data: Path, used: Kept, **outcome) -> None:
    """Keep how it went. Meanwhile another password can have been chosen: then what arrived is of
    the one before, and is still to be replaced."""
    with one_at_a_time(data, "file"):
        now = load(data)
        if now is None:
            return
        if now.key != used.key:
            outcome["replaces"] = now.replaces or "made" in outcome
        _save(data, replace(now, **outcome))


def in_store(store: str, script: str, args: list[str], ssh: Path | None, stop: StopSignal) -> str:
    """The last line that *script* says on the machine of the remote store, with the folder of the
    store as ``$1`` and then *args*.

    Raises:
        NoAnswer: It did not run, or not whole.
        Stopped: It was asked to stop.
    """
    there = remote(store)
    stop.check()
    try:
        result = run_script(there, script, [there.path if there else store, *args], ssh, stop,
                            ANSWER_LIMIT)
    except subprocess.TimeoutExpired:
        raise NoAnswer(f"no answer within {ANSWER_LIMIT} seconds") from None
    except OSError as exc:
        raise NoAnswer(exc.strerror or str(exc)) from None
    stop.check()
    if result.returncode != 0:
        raise NoAnswer(what_went_wrong(result))
    return (result.stdout.strip().splitlines() or [""])[-1]


def _send(server: Server, backup: dict, store: str, kept: Kept, stop: StopSignal) -> int:
    """Send a new copy; returns its size."""
    if reason := why_not_used(store):
        raise CopyFailed(reason)
    there = remote(store)
    folder = there.path if there else store
    ssh_config = server.ssh_dir / "ssh_config"
    ssh = ssh_config if ssh_config.exists() else None

    def ask(script: str, *args: str) -> str:
        try:
            return in_store(store, script, list(args), ssh, stop)
        except NoAnswer as exc:
            raise CopyFailed(_not_sent(str(exc))) from None

    if ask(_LOOK) != "ready":
        raise CopyFailed(
            f"No copy of the settings was sent to the remote store {store}: the file {MARKER} is "
            "not there. The first backup to it makes that file. If there are backups already, "
            "its drive may not be mounted.")
    with tempfile.TemporaryDirectory() as tmp:
        sent = Path(tmp) / f".{kept.name}.part"
        try:
            payload = collect(server.config, server.ssh_dir, server.db, app_version())
            write_whole(sent, encrypt(payload, kept.key))
            size = sent.stat().st_size
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise CopyFailed(f"The copy of the settings could not be made: {exc}") from exc
        limit = sync_bandwidth_limit(backup, {})
        # In place, so what a broken connection leaves there has one name, which the next one uses
        cmd = ["rsync", "--inplace", "--whole-file", "--ignore-times", f"--timeout={STALL_LIMIT}",
               *([f"--bwlimit={limit}"] if limit else []),
               *(["-e", rsync_ssh_command(ssh)] if there else []),
               str(sent), f"{f'{there.login}:' if there else ''}{folder.rstrip('/')}/"]
        stop.check()
        try:
            result = stop.run(cmd, text=True, errors="replace")
        except OSError as exc:
            raise CopyFailed(_not_sent(exc.strerror or str(exc))) from None
        stop.check()
        if result.returncode != 0:
            raise CopyFailed(_not_sent(what_went_wrong(result)))
        if ask(_PUT, sent.name, str(size), kept.name, kept.previous,
               "replace" if kept.replaces else "keep") != "done":
            raise CopyFailed(_not_sent("no answer of the remote store"))
    return size


def _not_sent(error: str) -> str:
    return f"The copy of the settings could not be sent to the remote store: {error}"
