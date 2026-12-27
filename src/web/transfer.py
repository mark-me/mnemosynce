"""Putting an export of another server in place on this one (``backup_server.export_file`` makes
and opens the file). An import reads only the names that an export may hold, and writes each to a
path of its own, never where a name in the archive says.
"""

import json
import re
import secrets
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from backup_server.export_file import Payload, unpack
from config import key_hosts
from config.files import write_whole
from web import config_history

# ----------------------------------------------------------------------------
# Applying an import
# ----------------------------------------------------------------------------

def apply(payload: Payload, config_path: Path, ssh_dir: Path, db_path: Path) -> None:
    """Put an export in place on this server.

    - The versions of the configuration's history join this server's; the
      configuration is then written as a save, so the one it replaces stays
      in the history, and the imported one is the newest.
    - The keys keep their names and rights; a key of the same name is
      replaced. Trusted host keys are added to those there are, and the
      hosts the keys are tied to replace those of the same keys.
    - The run history replaces this server's.
    """
    files = payload.files
    # The configuration it replaces goes into the history first, before the
    # versions of the other server join it
    config_history.keep_outside_change(config_path)
    history = config_history.history_dir(config_path)
    for name, data in files.items():
        if name.startswith("config_history/"):
            history.mkdir(parents=True, exist_ok=True)
            target = history / name.split("/", 1)[1]
            if not target.exists():
                write_whole(target, data, 0o644)

    ssh_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        if not name.startswith("ssh/") or name in ("ssh/known_hosts", f"ssh/{key_hosts.FILE}"):
            continue
        public = name.endswith(".pub")
        write_whole(ssh_dir / name.split("/", 1)[1], data,
                    (payload.modes.get(name, 0o644) & 0o644) if public else 0o600)
    if "ssh/known_hosts" in files:
        known = ssh_dir / "known_hosts"
        have = known.read_text(encoding="utf-8").splitlines() if known.exists() else []
        add = [line for line in files["ssh/known_hosts"].decode("utf-8", "replace").splitlines()
               if line.strip() and line not in have]
        write_whole(known, ("\n".join([*have, *add]) + "\n").encode(), 0o644)
    if f"ssh/{key_hosts.FILE}" in files:
        try:
            imported = json.loads(files[f"ssh/{key_hosts.FILE}"])
        except ValueError:
            imported = {}
        ties = key_hosts.load(ssh_dir)
        if isinstance(imported, dict):
            ties.update({str(k): [h for h in v if isinstance(h, str) and key_hosts.valid_host(h)]
                         for k, v in imported.items() if isinstance(v, list)})
        key_hosts.save(ssh_dir, ties)
    key_hosts.write_ssh_config(ssh_dir)

    if "log.db" in files:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "log.db"
            source.write_bytes(files["log.db"])
            src = sqlite3.connect(source)
            dst = sqlite3.connect(db_path)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()

    if "backup_config.yml" in files:
        config_history.write_config(config_path, files["backup_config.yml"].decode("utf-8"),
                                    "import", check_outside=False)


# ----------------------------------------------------------------------------
# An import waiting for its confirmation
# ----------------------------------------------------------------------------

PENDING_DIR = ".import"
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
_PENDING_MAX_AGE = 3600


def _pending_dir(data_root: Path) -> Path:
    return Path(data_root) / PENDING_DIR


def hold(data_root: Path, archive: bytes) -> str:
    """Keep a decrypted export until it is confirmed or cancelled; returns
    its token. It is readable by Mnemosynce only, as the keys in the data
    folder are, and one older than an hour is removed with the next."""
    folder = _pending_dir(data_root)
    folder.mkdir(mode=0o700, exist_ok=True)
    now = datetime.now(UTC).timestamp()
    for old in folder.iterdir():
        if now - old.stat().st_mtime > _PENDING_MAX_AGE:
            old.unlink(missing_ok=True)
    token = secrets.token_urlsafe(24)
    write_whole(folder / token, archive, 0o600)
    return token


def _held_path(data_root: Path, token: str) -> Path | None:
    """The file of a held export, looked up among those there are, so the
    token from a request never makes a path."""
    folder = _pending_dir(data_root)
    if not _TOKEN_RE.match(token or "") or not folder.is_dir():
        return None
    return next((p for p in folder.iterdir() if p.name == token), None)


def held(data_root: Path, token: str) -> Payload | None:
    """A held export; None when there is none by that token, or it expired."""
    path = _held_path(data_root, token)
    if path is None:
        return None
    if datetime.now(UTC).timestamp() - path.stat().st_mtime > _PENDING_MAX_AGE:
        path.unlink(missing_ok=True)
        return None
    return unpack(path.read_bytes())


def release(data_root: Path, token: str) -> None:
    """Remove a held export."""
    path = _held_path(data_root, token)
    if path is not None:
        path.unlink(missing_ok=True)
