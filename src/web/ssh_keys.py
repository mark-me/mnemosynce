"""The SSH keys there are and the machines they are for, as the SSH keys page and the setup wizard
show them. Which key is offered to which host is in ``config.key_hosts``."""

from pathlib import Path

from flask import current_app

from backup_server.remote import remote
from config import key_hosts
from web.config_file import read_config
from web.setup_state import remote_locations


def key_dir() -> Path:
    return current_app.config["SSH_KEY_DIR"]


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
