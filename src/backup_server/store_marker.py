"""Whether a store is the one that was used before: a store on a drive that is not mounted is
an empty folder, or none, and a backup would go to the system drive without anybody noticing.

Each store, local and remote, gets a small file, ``MARKER``, at its first backup. The database
remembers that it is there (``LogDB.mark_store``). When the file is missing later, the store is
refused, and nothing is written to it, until the file is back or the store is accepted on the
dashboard (``LogDB.accept_store``).

A store from before there was such a file gets one when it holds snapshots. When it holds none
while the run history has a backup to it, it is refused as well.
"""

import logging
import subprocess
from collections.abc import Callable

from .database import LOCAL, LogDB

logger = logging.getLogger(__name__)

MARKER = ".mnemosynce-store"

# What a script says of the store
_MARKED = "marked"
_SNAPSHOTS = "snapshots"
_NOTHING = "nothing"

# POSIX sh, as they also run on the machine of the remote store: they go to the input of
# ``sh -s``, so no login shell there reads them; $1 is the store
_LOOK = f"""
if [ -e "$1/{MARKER}" ]; then echo {_MARKED}; exit; fi
for d in "$1"/*/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]/; do
    if [ -d "$d" ]; then echo {_SNAPSHOTS}; exit; fi
done
echo {_NOTHING}
"""
_MARK = f"""
mkdir -p -- "$1" && printf '%s\\n' \\
    'Mnemosynce knows by this file that this is its backup store, and that the drive is' \\
    'mounted. Leave it here: without it, no backup is made to this store.' > "$1/{MARKER}"
"""

# Runs a shell script with the store as $1, on the machine of the store
Shell = Callable[[str], subprocess.CompletedProcess]


def _this_machine(store: str) -> Shell:
    def run(script: str) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", "-s", "--", store], input=script,
                              capture_output=True, text=True, errors="replace")
    return run


def open_store(log_db: LogDB, which: str, store: str, shell: Shell | None = None) -> str | None:
    """Look whether *store* is the one used before, before anything is written to it, and
    leave the marker in it when it has none.

    Args:
        log_db: Remembers the stores that have a marker.
        which: ``LOCAL`` or ``REMOTE``.
        store: The store, as in the configuration.
        shell: Runs a script on the machine of the store; by default on this one.

    Returns:
        None when the store can be used, otherwise why not.
    """
    shell = shell or _this_machine(store)
    looked = shell(_LOOK)
    # The last line: a login shell can say something of its own first
    found = ((looked.stdout or "").strip().splitlines() or [""])[-1]
    if looked.returncode != 0 or found not in (_MARKED, _SNAPSHOTS, _NOTHING):
        error = ((looked.stderr or "").strip().splitlines() or
                 [f"exit code {looked.returncode}"])[-1]
        return f"Could not look whether the {which} store {store} is there: {error}"
    if found == _MARKED:
        log_db.mark_store(store)
        return None

    known = log_db.store_marker(store)
    if not known["accepted"] and (known["marked"] or (
            found == _NOTHING and log_db.store_was_used(which, store))):
        log_db.miss_store(store)
        return refusal(which, store)

    marked = shell(_MARK)
    if marked.returncode != 0:
        # The backup says itself what is wrong when it cannot write there either
        logger.warning("Could not write %s in the %s store %s: %s", MARKER, which, store,
                       (marked.stderr or "").strip())
        return None
    logger.info("Wrote %s in the %s store %s", MARKER, which, store)
    log_db.mark_store(store)
    return None


def refusal(which: str, store: str) -> str:
    """Why nothing is written to a store that is not the one used before."""
    name = "local" if which == LOCAL else "remote"
    return (f"The {name} store {store} is not the one used before: the file {MARKER} is not "
            "there, so its drive may not be mounted. Nothing was written to it. Mount the drive "
            "and run the backup again. If you replaced or emptied the store yourself, accept it "
            "on the dashboard.")
