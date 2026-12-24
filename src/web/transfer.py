"""Moving to another server: an export of the data folder, and its import.

An export holds what a new server needs to go on where the old one stopped:
the configuration and its history, the SSH keys of the web UI with the
hosts they are tied to, the trusted host keys, and the run history. Not the
snapshots, which move with their disks, nor the mounted keys and the
environment, which come from outside Mnemosynce.

The file is always encrypted with a password, as it holds the private keys
to every machine that is backed up. Its layout::

    MNEMOSYNCE-EXPORT\\n
    {"format": 1, "version": "0.11.0", "created": "...", "kdf": {...},
     "salt": "...", "nonce": "..."}\\n
    <AES-256-GCM of a gzipped tar>

The key is derived from the password with scrypt, with the parameters in
the header; the header is the associated data of the encryption, so a header
that was changed fails to decrypt as a wrong password does. The tar holds
``manifest.json`` (what the export holds, shown before an import), and the
files by the names in ``_MEMBER_RE``; an import reads only those names, and
writes each to a path of its own, never where a name in the archive says.
"""

import base64
import io
import json
import os
import re
import secrets
import sqlite3
import tarfile
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from config import key_hosts
from web import config_history
from web.i18n import _

MAGIC = b"MNEMOSYNCE-EXPORT\n"
FORMAT = 1
MIN_PASSWORD = 10
# scrypt as OWASP advises it: 128 MiB of memory per derivation
_KDF = {"name": "scrypt", "n": 2**17, "r": 8, "p": 1}
_KDF_LIMITS = {"n": 2**20, "r": 32, "p": 16}
_HEADER_MAX = 4096

_KEY_NAME = r"[A-Za-z0-9_-]{1,100}"
_MEMBER_RE = re.compile(
    r"^(manifest\.json|backup_config\.yml|log\.db|ssh/known_hosts|ssh/key_hosts\.json"
    rf"|ssh/{_KEY_NAME}(\.pub)?"
    r"|config_history/\d{8}-\d{6}-\d{6}-[a-z_]+\.yml)$"
)
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)")


class ExportError(ValueError):
    """An export that cannot be made or opened; the message says why."""


@dataclass
class Payload:
    """An export, decrypted: its manifest and its files by name."""

    manifest: dict
    files: dict[str, bytes] = field(default_factory=dict)
    modes: dict[str, int] = field(default_factory=dict)


# ----------------------------------------------------------------------------
# Versions
# ----------------------------------------------------------------------------

def _release(version: str) -> tuple[int, int, int] | None:
    m = _VERSION_RE.match(version or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def newer(exported: str, running: str) -> bool:
    """Whether an export of ``exported`` comes from a newer Mnemosynce than
    ``running``; a version that is not a release, such as ``dev``, is never
    newer."""
    a, b = _release(exported), _release(running)
    return bool(a and b and a > b)


# ----------------------------------------------------------------------------
# Making an export
# ----------------------------------------------------------------------------

def _db_copy(db_path: Path) -> bytes | None:
    """The run history as one consistent copy, also while a run writes to it,
    through SQLite's backup."""
    if not db_path.exists():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "log.db"
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(copy)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return copy.read_bytes()


def _runs(db: bytes | None) -> int:
    if not db:
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "log.db"
        path.write_bytes(db)
        conn = sqlite3.connect(path)
        try:
            return conn.execute("SELECT COUNT(*) FROM task_run").fetchone()[0]
        except sqlite3.Error:
            return 0
        finally:
            conn.close()


def _tasks(config_text: str) -> list[str]:
    import yaml

    try:
        parsed = yaml.safe_load(config_text)
    except yaml.YAMLError:
        return []
    tasks = parsed.get("tasks") if isinstance(parsed, dict) else None
    return [str(t.get("name")) for t in tasks or [] if isinstance(t, dict) and t.get("name")]


def collect(config_path: Path, ssh_dir: Path, db_path: Path, version: str) -> Payload:
    """What an export holds, read from this server."""
    files: dict[str, bytes] = {}
    modes: dict[str, int] = {}
    if config_path.exists():
        files["backup_config.yml"] = config_path.read_bytes()
    history = config_history.history_dir(config_path)
    for version_file in sorted(history.glob("*.yml")) if history.is_dir() else []:
        name = f"config_history/{version_file.name}"
        if _MEMBER_RE.match(name):
            files[name] = version_file.read_bytes()
    keys = []
    for pub in sorted(ssh_dir.glob("*.pub")):
        private = pub.with_suffix("")
        if private.exists() and re.fullmatch(_KEY_NAME, private.name):
            keys.append(private.name)
            for path in (private, pub):
                files[f"ssh/{path.name}"] = path.read_bytes()
                modes[f"ssh/{path.name}"] = path.stat().st_mode & 0o777
    for name in ("known_hosts", key_hosts.FILE):
        if (ssh_dir / name).exists():
            files[f"ssh/{name}"] = (ssh_dir / name).read_bytes()
    db = _db_copy(db_path)
    if db is not None:
        files["log.db"] = db
    known = files.get("ssh/known_hosts", b"").decode("utf-8", "replace")
    manifest = {
        "format": FORMAT,
        "version": version,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "tasks": _tasks(files.get("backup_config.yml", b"").decode("utf-8", "replace")),
        "keys": keys,
        "host_keys": sum(1 for line in known.splitlines() if line.strip()
                         and not line.startswith("#")),
        "runs": _runs(db),
        "config_versions": sum(1 for n in files if n.startswith("config_history/")),
        "mounted_keys": [str(p) for p in key_hosts.mounted_keys()],
    }
    return Payload(manifest, files, modes)


def _tar(payload: Payload) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        members = {"manifest.json": json.dumps(payload.manifest, indent=2).encode(),
                   **payload.files}
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = payload.modes.get(name, 0o600)
            info.mtime = int(datetime.now(UTC).timestamp())
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def _key(password: str, salt: bytes, kdf: dict) -> bytes:
    return Scrypt(salt=salt, length=32, n=kdf["n"], r=kdf["r"], p=kdf["p"]) \
        .derive(password.encode("utf-8"))


def encrypt(payload: Payload, password: str) -> bytes:
    """The export file: the header, then the payload encrypted with a key
    from the password."""
    if len(password) < MIN_PASSWORD:
        raise ExportError(_("The password needs at least %(count)s characters.",
                            count=MIN_PASSWORD))
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    header = MAGIC + json.dumps({
        "format": FORMAT,
        "version": payload.manifest["version"],
        "created": payload.manifest["created"],
        "kdf": _KDF,
        "salt": base64.b64encode(salt).decode(),
        "nonce": base64.b64encode(nonce).decode(),
    }).encode() + b"\n"
    return header + AESGCM(_key(password, salt, _KDF)).encrypt(nonce, _tar(payload), header)


# ----------------------------------------------------------------------------
# Opening an export
# ----------------------------------------------------------------------------

def read_header(blob: bytes) -> tuple[dict, bytes, bytes]:
    """The header of an export, the header's bytes, and what follows."""
    damaged = ExportError(_("This is not a Mnemosynce export, or the file is damaged."))
    if not blob.startswith(MAGIC):
        raise damaged
    end = blob.find(b"\n", len(MAGIC), len(MAGIC) + _HEADER_MAX)
    if end < 0:
        raise damaged
    try:
        header = json.loads(blob[len(MAGIC):end])
        kdf = header["kdf"]
        ok = (isinstance(header, dict) and kdf.get("name") == "scrypt"
              and all(isinstance(kdf.get(k), int) and 0 < kdf[k] <= limit
                      for k, limit in _KDF_LIMITS.items())
              and len(base64.b64decode(header["salt"])) == 16
              and len(base64.b64decode(header["nonce"])) == 12)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise damaged from None
    if not ok:
        raise damaged
    return header, blob[:end + 1], blob[end + 1:]


def decrypt(blob: bytes, password: str, running: str) -> bytes:
    """The payload of an export, as a gzipped tar.

    Raises:
        ExportError: For a file that is not an export or is damaged, one from
            a newer format or version, and a wrong password.
    """
    header, header_bytes, ciphertext = read_header(blob)
    if header.get("format") != FORMAT:
        raise ExportError(_("This export is of a newer format than this version of Mnemosynce "
                            "reads (%(running)s): update Mnemosynce first.", running=running))
    exported = str(header.get("version", ""))
    if newer(exported, running):
        raise ExportError(_("This export comes from Mnemosynce %(exported)s, newer than this one "
                            "(%(running)s): update Mnemosynce to %(exported)s or later first.",
                            exported=exported, running=running))
    key = _key(password, base64.b64decode(header["salt"]), header["kdf"])
    try:
        return AESGCM(key).decrypt(base64.b64decode(header["nonce"]), ciphertext, header_bytes)
    except InvalidTag:
        raise ExportError(_("The password is not the one this export was made with, "
                            "or the file is damaged.")) from None


def unpack(archive: bytes) -> Payload:
    """The files of a decrypted export, by the names an export may hold."""
    files: dict[str, bytes] = {}
    modes: dict[str, int] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile() or not _MEMBER_RE.match(member.name):
                    continue
                handle = tar.extractfile(member)
                if handle is not None:
                    files[member.name] = handle.read()
                    modes[member.name] = member.mode & 0o777
    except (tarfile.TarError, OSError, EOFError):
        raise ExportError(_("The export is damaged: its contents cannot be read.")) from None
    try:
        manifest = json.loads(files.pop("manifest.json"))
    except (KeyError, ValueError):
        raise ExportError(
            _("The export is damaged: it says nothing of what it holds.")) from None
    if not isinstance(manifest, dict):
        raise ExportError(
            _("The export is damaged: it says nothing of what it holds."))
    return Payload(manifest, files, modes)


# ----------------------------------------------------------------------------
# Applying an import
# ----------------------------------------------------------------------------

def _write_file(path: Path, data: bytes, mode: int) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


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
                _write_file(target, data, 0o644)

    ssh_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        if not name.startswith("ssh/") or name in ("ssh/known_hosts", f"ssh/{key_hosts.FILE}"):
            continue
        public = name.endswith(".pub")
        _write_file(ssh_dir / name.split("/", 1)[1], data,
                    (payload.modes.get(name, 0o644) & 0o644) if public else 0o600)
    if "ssh/known_hosts" in files:
        known = ssh_dir / "known_hosts"
        have = known.read_text(encoding="utf-8").splitlines() if known.exists() else []
        add = [line for line in files["ssh/known_hosts"].decode("utf-8", "replace").splitlines()
               if line.strip() and line not in have]
        _write_file(known, ("\n".join([*have, *add]) + "\n").encode(), 0o644)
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
    _write_file(folder / token, archive, 0o600)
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
