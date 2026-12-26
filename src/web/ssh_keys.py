"""The SSH keys there are, the machines they are for and the host keys that are trusted, as the
Machines page and the setup wizard show them. Which key is offered to which host is in
``config.key_hosts``."""

import logging
import re
import subprocess
from pathlib import Path

from flask import current_app

from backup_server.remote import remote
from config import key_hosts
from web.config_file import read_config
from web.i18n import _
from web.setup_state import remote_locations

logger = logging.getLogger(__name__)


def key_dir() -> Path:
    return current_app.config["SSH_KEY_DIR"]


def known_hosts_path() -> Path:
    """The file with the host keys that are trusted."""
    return Path(current_app.config["DATA_ROOT"]) / "ssh" / "known_hosts"


def is_trusted(host: str) -> bool:
    """Whether a host key of ``host`` is trusted, as the file on this server has it."""
    known_hosts = known_hosts_path()
    if not known_hosts.exists():
        return False
    try:
        check = subprocess.run(["ssh-keygen", "-F", host, "-f", str(known_hosts)],
                               capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return check.returncode == 0


def make_key(name: str, comment: str) -> str | None:
    """Make an ed25519 key ``name`` without a passphrase; the error, if any."""
    key_path = key_dir() / name
    result = subprocess.run(
        ["ssh-keygen", "-t", "ed25519", "-f", str(key_path), "-C", comment, "-N", "", "-q"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error("ssh-keygen failed: %s", result.stderr)
        return _("Key generation failed; the server log has the details.")
    # Ensure private key is readable only by owner
    key_path.chmod(0o600)
    return None


def key_for(keys: list[dict], host: str) -> dict | None:
    """The key to install on ``host``, of those that ``list_keys`` gives: one tied to it, else
    one for every host, that with the name of the host first."""
    if tied := next((k for k in keys if host in k["hosts"]), None):
        return tied
    untied = [k for k in keys if not k["hosts"]]
    return next((k for k in untied if k["name"] == key_name(host)), next(iter(untied), None))


def key_name(host: str) -> str:
    """The name of a key for ``host``: a file name without dots, such as ``nas-example``."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", host).strip("-") or "machine"


def list_keys() -> list:
    """Return a list of dicts describing each keypair in SSH_KEY_DIR, each
    with ``hosts``, the hosts it is tied to: empty for every host."""
    ssh_dir = key_dir()
    ties = key_hosts.load(ssh_dir)
    keys = []
    for pub in sorted(ssh_dir.glob("*.pub")):
        private = pub.with_suffix("")
        keys.append(
            {
                "name": private.name,
                "public_key": pub.read_text(encoding="utf-8").strip(),
                "has_private": private.exists(),
                "hosts": ties.get(private.name, []),
            }
        )
    return keys


def config_hosts() -> list[str]:
    """The hosts of the configuration, to offer when a key is tied to hosts."""
    return sorted({loc["host"] for loc in remote_locations(read_config(current_app))})


def remote_store() -> dict:
    """The remote store and the key that reaches it, for its section:

    - ``kind``: ``none`` (not in the configuration yet), ``local`` (a path,
      which needs no key) or ``remote`` (``user@host:path``);
    - ``address``, and for a remote store ``user``, ``host`` and ``path``;
    - ``mounted``: the mounted keys there are, offered to the store first;
    - ``key``: the key made here for it, as ``list_keys`` gives one, or None;
    - ``tied``: whether that key is tied to the store's host as it is now.
    """
    address = str(read_config(current_app).get("dir_backup_remote") or "").strip()
    store: dict = {"kind": "none", "address": address,
                   "mounted": [str(p) for p in key_hosts.mounted_keys()],
                   "key": next((k for k in list_keys()
                                if k["name"] == key_hosts.REMOTE_STORE_KEY), None)}
    if not address:
        return store
    there = remote(address, as_written=True)
    if not there:
        store["kind"] = "local"
        return store
    store.update(kind="remote", **there._asdict())
    store["tied"] = bool(store["key"]) and there.host in store["key"]["hosts"]
    return store
