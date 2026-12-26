"""Which hosts each SSH key is for.

``key_hosts.json`` in the SSH key folder holds per key, by name, the hosts it
is offered to, such as ``{"remote-store": ["nas"]}``. A key that is not in it,
or has no hosts, is offered to every host, as every key was before keys could
be tied to a host. ``ssh_config`` is written from it (``config.BaseConfig``):
a ``Host`` block per host with its keys, before ``Host *`` with the keys for
every host, so a host is offered its own keys first and never the keys of
another host, and does not refuse the login after too many keys
(``MaxAuthTries``).

A host is matched as ssh is given it: the name or address in ``user@host:``.
"""

import json
import os
import re
import tempfile
from pathlib import Path

FILE = "key_hosts.json"
# The key that is made for the remote store on the Machines page and in the setup wizard
REMOTE_STORE_KEY = "remote-store"
# Keys mounted into the container, such as by sops-nix: offered to every
# host, and to the remote store's host first
MOUNTED_KEYS = (
    Path("/root/.ssh/id_ed25519_backup"),
    Path("/root/.ssh/id_ed25519"),
    Path("/root/.ssh/id_rsa"),
)

# A host name or address as ssh_config may hold it in a Host line: no space,
# no pattern characters, nothing that would end the line
_HOST_RE = re.compile(r"^[A-Za-z0-9._:\[\]-]{1,253}$")


def valid_host(host: str) -> bool:
    """Whether ``host`` can be a host a key is tied to."""
    return bool(_HOST_RE.match(host or ""))


def load(ssh_dir: Path) -> dict[str, list[str]]:
    """Per key name its hosts; a file that is missing or cannot be read
    ties no key, so every key goes to every host."""
    try:
        data = json.loads((Path(ssh_dir) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(name): [h for h in hosts if isinstance(h, str) and valid_host(h)]
            for name, hosts in data.items() if isinstance(hosts, list)}


def save(ssh_dir: Path, ties: dict[str, list[str]]) -> None:
    """Write the ties, leaving out keys with no hosts; atomically, so ssh
    never reads half a file."""
    ties = {name: sorted(set(hosts)) for name, hosts in ties.items() if hosts}
    fd, tmp = tempfile.mkstemp(dir=ssh_dir, prefix=f".{FILE}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(ties, fh, indent=2, sort_keys=True)
        os.replace(tmp, Path(ssh_dir) / FILE)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def tie(ssh_dir: Path, name: str, hosts: list[str]) -> None:
    """Tie the key ``name`` to ``hosts``; no hosts: every host."""
    ties = load(ssh_dir)
    ties[name] = [h for h in hosts if valid_host(h)]
    save(ssh_dir, ties)


def mounted_keys() -> list[Path]:
    """The mounted keys that are there."""
    found = []
    for path in MOUNTED_KEYS:
        try:
            if path.exists():
                found.append(path)
        except OSError:
            continue
    return found


def ssh_config(ssh_dir: Path, known_hosts: Path) -> str:
    """The text of ``ssh_config``: a block per host with the keys tied to it,
    the mounted keys first for the remote store's host, then ``Host *`` with
    the settings for every host and the keys for every host."""
    ssh_dir = Path(ssh_dir)
    ties = load(ssh_dir)
    own = [pub.with_suffix("") for pub in sorted(ssh_dir.glob("*.pub"))
           if pub.with_suffix("").exists()]
    mounted = mounted_keys()
    store_hosts = set(ties.get(REMOTE_STORE_KEY, []))

    per_host: dict[str, list[Path]] = {}
    untied: list[Path] = []
    for key in own:
        hosts = ties.get(key.name)
        if not hosts:
            untied.append(key)
        for host in hosts or []:
            per_host.setdefault(host, []).append(key)

    blocks = []
    for host in sorted(per_host):
        keys = [*mounted, *per_host[host]] if host in store_hosts else per_host[host]
        blocks.append(f"Host {host}\n" + "".join(f"    IdentityFile {k}\n" for k in keys))
    blocks.append(
        "Host *\n"
        f"    UserKnownHostsFile {known_hosts}\n"
        "    StrictHostKeyChecking yes\n"
        "    IdentitiesOnly yes\n"
        "    ServerAliveInterval 60\n"
        "    ServerAliveCountMax 10\n"
        + "".join(f"    IdentityFile {k}\n" for k in [*untied, *mounted])
    )
    return "\n".join(blocks)


def write_ssh_config(ssh_dir: Path) -> None:
    """Write ``ssh_config`` in ``ssh_dir`` from the keys there and their hosts.

    Written to a temporary file and renamed over the old one: a backup that
    starts ssh meanwhile reads either the old or the new config, never a
    half-written one. The rename is atomic within one directory.
    """
    ssh_dir = Path(ssh_dir)
    content = ssh_config(ssh_dir, ssh_dir / "known_hosts")
    fd, tmp_name = tempfile.mkstemp(dir=ssh_dir, prefix=".ssh_config.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, ssh_dir / "ssh_config")
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
