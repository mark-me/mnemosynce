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


def remote(location: str, with_path: bool = True) -> Remote | None:
    """The other machine that *location* is on and its folder there; None for this machine.

    ``user@host:`` without a folder is None too, as there is nowhere to go; for a form, which
    shows what is still to fill in, it is a machine with ``with_path=False``.
    """
    match = _REMOTE_RE.fullmatch(location)
    if not match or (with_path and not match["path"]):
        return None
    return Remote(**match.groupdict())


def is_user(text: str) -> bool:
    """Whether *text* can be the user of a login."""
    return bool(_USER_RE.fullmatch(text))


def is_host(text: str) -> bool:
    """Whether *text* can be the name or address of a machine."""
    return bool(_HOST_RE.fullmatch(text))
