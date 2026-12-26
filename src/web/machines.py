"""The other machines this server reaches, for the Machines page: per host what it is used for, the
key it is offered, whether its host key is trusted, and which logins passed their test.

Nothing here contacts a machine: it comes from the configuration, the keys and the trusted host
keys on this server, and the stored results of the tests.
"""

from backup_server.remote import remote
from config import key_hosts
from web.config_file import read_config, tasks_of
from web.setup_state import connection_targets
from web.ssh_keys import is_trusted, key_for, list_keys


def _host(location) -> str | None:
    """The host of a folder on another machine; None for one on this server."""
    there = remote(str(location or "").strip(), as_written=True)
    return there.host if there else None


def _machine(host: str, logins: list[dict], tasks: list[str], store: bool,
             keys: list[dict], mounted: list[str]) -> dict:
    """One machine, as :func:`machines` gives it."""
    own = [key for key in keys if host in key["hosts"]]
    # The key its section on the page makes: that of the store has a fixed name
    store_key = next((k for k in keys if k["name"] == key_hosts.REMOTE_STORE_KEY), None) \
        if store else None
    if own:
        offered = own
    elif store and mounted:
        offered = []
    elif store_key and not store_key["hosts"]:
        offered = [store_key]
    else:
        key = key_for(keys, host)
        offered = [key] if key else []
    # Every host is offered the mounted keys; they are what reaches it when it has no other,
    # and what the store is offered first
    shown_mounted = mounted if store or not offered else []
    has_key = bool(shown_mounted) or any(key["has_private"] for key in offered)
    trusted = is_trusted(host)
    tested = all(login["tested"] for login in logins)
    return {
        "host": host, "store": store, "tasks": tasks, "logins": logins,
        "offered": offered, "mounted": shown_mounted, "has_key": has_key,
        "moved": bool(not own and store_key and store_key["hosts"]),
        "can_make_key": not own and not store_key and not (store and mounted),
        "trusted": trusted, "tested": tested, "ready": has_key and trusted and tested,
    }


def machines(app) -> list[dict]:
    """Every other machine, one per host: those of the configuration, the remote store first,
    then the hosts of a key that no machine in the configuration uses.

    Returns:
        list[dict]: Per machine

        - ``host``, ``store`` (it holds the remote store) and ``tasks``, the names of the
          tasks that copy from it;
        - ``logins``: as ``connection_targets`` gives them; none for a machine that is not in
          the configuration;
        - ``offered``: the keys tied to it, else the one for every host that it is offered, and
          ``mounted``, the mounted keys that reach it;
        - ``has_key``, ``trusted`` and ``tested``: how far it is, and ``ready``: all three;
        - ``can_make_key``: a key of its own can be made, and ``moved``: the remote store's
          key is tied to another host.
    """
    config = read_config(app)
    store = _host(config.get("dir_backup_remote"))
    keys = list_keys()
    mounted = [str(path) for path in key_hosts.mounted_keys()]
    logins: dict[str, list[dict]] = {}
    for target in connection_targets(app):
        logins.setdefault(target["host"], []).append(target)
    tasks: dict[str, list[str]] = {}
    for task in tasks_of(config):
        if host := _host(task.get("dir_source")):
            tasks.setdefault(host, []).append(str(task.get("name") or ""))

    found = [_machine(host, there, tasks.get(host, []), host == store, keys, mounted)
             for host, there in logins.items()]
    # A key that is tied to other hosts is for a machine that is not in the configuration yet,
    # or not any more. The store's key that is tied elsewhere shows with the store.
    spare = [key for key in _not_in(found, keys)
             if not (store and key["name"] == key_hosts.REMOTE_STORE_KEY)]
    others = sorted({host for key in spare for host in key["hosts"]})
    return found + [_machine(host, [], [], False, keys, mounted) for host in others]


def _not_in(found: list[dict], keys: list[dict]) -> list[dict]:
    used = {key["name"] for machine in found for key in machine["offered"]}
    return [key for key in keys if key["name"] not in used]


def other_keys(found: list[dict]) -> list[dict]:
    """The keys that none of these machines shows."""
    return _not_in(found, list_keys())
