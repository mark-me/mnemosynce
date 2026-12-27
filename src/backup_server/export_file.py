"""The export of a server: one encrypted file with what a new server needs to go on where the
old one stopped. The web UI gives it to who asks (``web.transfer``), and the copy of the settings
on the remote store is one too (``backup_server.settings_copy``).

It holds the configuration and its history, the SSH keys of the web UI with the hosts they are
tied to, the trusted host keys, and the run history. Not the snapshots, which move with their
disks, nor the mounted keys and the environment, which come from outside Mnemosynce.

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
import re
import secrets
import sqlite3
import tarfile
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from config import key_hosts

MAGIC = b"MNEMOSYNCE-EXPORT\n"
FORMAT = 1
MIN_PASSWORD = 10
# scrypt as OWASP advises it: 128 MiB of memory per derivation
_KDF = {"name": "scrypt", "n": 2**17, "r": 8, "p": 1}
_KDF_LIMITS = {"n": 2**20, "r": 32, "p": 16}
_HEADER_MAX = 4096
#: The folder of the versions of the configuration, next to it
HISTORY_DIR = "config_history"

_KEY_NAME = r"[A-Za-z0-9_-]{1,100}"
_MEMBER_RE = re.compile(
    r"^(manifest\.json|backup_config\.yml|log\.db|ssh/known_hosts|ssh/key_hosts\.json"
    rf"|ssh/{_KEY_NAME}(\.pub)?"
    r"|config_history/\d{8}-\d{6}-\d{6}-[a-z_]+\.yml)$"
)
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)")


class ExportError(ValueError):
    """An export that cannot be made or opened; the message says why, and is one of
    ``backup_server.messages``."""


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
    """The names of the tasks; none of a configuration that cannot be read, which is exported
    as it is."""
    try:
        settings = yaml.safe_load(config_text)
    except (yaml.YAMLError, ValueError):
        return []
    tasks = settings.get("tasks") if isinstance(settings, dict) else None
    return [str(t["name"]) for t in (tasks if isinstance(tasks, list) else [])
            if isinstance(t, dict) and t.get("name")]


def collect(config_path: Path, ssh_dir: Path, db_path: Path, version: str) -> Payload:
    """What an export holds, read from this server."""
    files: dict[str, bytes] = {}
    modes: dict[str, int] = {}
    if config_path.exists():
        files["backup_config.yml"] = config_path.read_bytes()
    history = config_path.parent / HISTORY_DIR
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


def derive(password: str, salt: bytes, kdf: dict) -> bytes:
    """What a password is made into with a salt and the parameters of scrypt."""
    return Scrypt(salt=salt, length=32, n=kdf["n"], r=kdf["r"], p=kdf["p"]) \
        .derive(password.encode("utf-8"))


@dataclass(frozen=True)
class Key:
    """What a password was made into: it encrypts without the password, which cannot be found
    back from it. The salt and the parameters go in the header, so the password opens the file."""

    key: bytes = field(repr=False)
    salt: bytes = field(repr=False)
    kdf: dict = field(default_factory=lambda: dict(_KDF))


def make_key(password: str) -> Key:
    """The key of a new password.

    Raises:
        ExportError: It is too short.
    """
    if len(password) < MIN_PASSWORD:
        raise ExportError(f"The password needs at least {MIN_PASSWORD} characters.")
    salt = secrets.token_bytes(16)
    return Key(derive(password, salt, _KDF), salt)


def encrypt(payload: Payload, key: Key) -> bytes:
    """The export file: the header, then the payload encrypted with *key*."""
    nonce = secrets.token_bytes(12)
    header = MAGIC + json.dumps({
        "format": FORMAT,
        "version": payload.manifest["version"],
        "created": payload.manifest["created"],
        "kdf": key.kdf,
        "salt": base64.b64encode(key.salt).decode(),
        "nonce": base64.b64encode(nonce).decode(),
    }).encode() + b"\n"
    return header + AESGCM(key.key).encrypt(nonce, _tar(payload), header)


# ----------------------------------------------------------------------------
# Opening an export
# ----------------------------------------------------------------------------

def read_header(blob: bytes) -> tuple[dict, bytes, bytes]:
    """The header of an export, the header's bytes, and what follows."""
    damaged = ExportError("This is not a Mnemosynce export, or the file is damaged.")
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


def decrypt(blob: bytes, password: str | Key, running: str) -> bytes:
    """The payload of an export, as a gzipped tar.

    Args:
        password: The password, or the key that was made from it.
        running: The version of this Mnemosynce.

    Raises:
        ExportError: For a file that is not an export or is damaged, one from
            a newer format or version, and a wrong password.
    """
    header, header_bytes, ciphertext = read_header(blob)
    if header.get("format") != FORMAT:
        raise ExportError("This export is of a newer format than this version of Mnemosynce "
                          f"reads ({running}): update Mnemosynce first.")
    exported = str(header.get("version", ""))
    if newer(exported, running):
        raise ExportError(f"This export comes from Mnemosynce {exported}, newer than this one "
                          f"({running}): update Mnemosynce to that version or later first.")
    key = password.key if isinstance(password, Key) \
        else derive(password, base64.b64decode(header["salt"]), header["kdf"])
    try:
        return AESGCM(key).decrypt(base64.b64decode(header["nonce"]), ciphertext, header_bytes)
    except InvalidTag:
        raise ExportError("The password is not the one this export was made with, "
                          "or the file is damaged.") from None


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
        raise ExportError("The export is damaged: its contents cannot be read.") from None
    try:
        manifest = json.loads(files.pop("manifest.json"))
    except (KeyError, ValueError):
        manifest = None
    if not isinstance(manifest, dict):
        raise ExportError("The export is damaged: it says nothing of what it holds.")
    return Payload(manifest, files, modes)
