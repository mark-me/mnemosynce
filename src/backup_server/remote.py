"""Whether a folder is on this machine or on another one, for the engine and the web UI.

``dir_source`` and ``dir_backup_remote`` hold either: a path, or ``user@host:path``. rsync decides
what a path means, so the rule here is rsync's: with a slash before the first colon it is on this
machine, whatever else is in its name, such as ``/srv/me@home: photos``. Unlike rsync,
Mnemosynce needs the user, so ``pc:/srv`` is no other machine here.
"""

import re
from typing import NamedTuple

# The host starts after the last @, as for ssh: a user can hold one, such as me@company
_REMOTE_RE = re.compile(r"(?P<user>[^:/]+)@(?P<host>[^@:/]+):(?P<path>.*)", re.DOTALL)
# On their own, as typed for a connection test: ssh, ssh-keyscan and ping would read a dash in
# front as an option. A host can be an IPv6 address here.
_USER_RE = re.compile(r"[^-:/][^:/]*")
_HOST_RE = re.compile(r"[^-@/\s][^@/\s]*")


class Remote(NamedTuple):
    """A folder on another machine."""
    user: str
    host: str
    path: str

    @property
    def login(self) -> str:
        """``user@host``, as ssh takes it."""
        return f"{self.user}@{self.host}"


def remote(location: str, as_written: bool = False) -> Remote | None:
    """The other machine that *location* is on and its folder there, as a command there takes it
    (``from_home``); None for this machine.

    ``user@host:`` without a folder is None too, as there is nowhere to go. For a page, which
    shows what is written and what is still to fill in, ``as_written`` gives both as they are.
    """
    match = _REMOTE_RE.fullmatch(location)
    if not match or not (as_written or match["path"]):
        return None
    there = Remote(**match.groupdict())
    return there if as_written else there._replace(path=from_home(there.path))


def rsync_place(location: str, *names: str) -> str:
    """A folder or file in *location* as rsync takes it, on this machine or another."""
    there = remote(location)
    start = f"{there.login}:{there.path}" if there else location
    return "/".join([start.rstrip("/"), *names])


def from_home(path: str) -> str:
    """*path* on another machine without a ``~`` for the home folder, which a quoted path in a
    command keeps as a folder of that name: a login starts in the home folder anyway."""
    if path != "~" and not path.startswith("~/"):
        return path
    return path[1:].lstrip("/") or "."


def why_not_used(location: str) -> str | None:
    """Why *location* is not given to ssh and rsync, which would read a dash in front as an
    option; None when it can be. For every location, on this machine too: rsync logs in without
    a user (``-x:/srv``), and takes a folder with a dash in front for an option as well."""
    there = remote(location, as_written=True)
    if location.startswith("-") or (there and there.host.startswith("-")):
        return (f"{location} cannot be used: it starts with a dash, or its host does. "
                "Correct it in the configuration.")
    return None


def is_user(text: str) -> bool:
    """Whether *text* can be the user of a login."""
    return bool(_USER_RE.fullmatch(text))


def is_host(text: str) -> bool:
    """Whether *text* can be the name or address of a machine."""
    return bool(_HOST_RE.fullmatch(text))
