"""Setup state: whether the wizard is finished.

Determines whether the four setup prerequisites have been met. Two facts that
cannot be derived from the filesystem, which hosts passed a connection test
and that setup was finished, are kept in ``setup_state.json`` next to
``backup_config.yml`` in the data folder, so they hold for every browser and
survive logging in again and restarting the server.

The four checks are:

1. **config** — ``backup_config.yml`` exists and passes structural validation.
2. **ssh_key** — at least one ed25519 keypair exists in ``SSH_KEY_DIR``.
   Automatically satisfied when the config has no remote sources.
3. **connection** — every remote host in the config (the remote store and
   remote sources) has passed an SSH connection test. A host that is new in
   the config counts as untested. Automatically satisfied when the config has
   no remote hosts.
4. **schedule** — a schedule has been saved and enabled.

Setup is **complete** when the config is valid and either all four checks
pass or setup was finished before: the user clicked "Finish setup", all
checks passed once, or, for an install from before the state file existed, a
valid task list together with backups in the run history (see
``_finished_before_upgrade``). A finished setup stays finished; a check that fails later,
such as remote hosts that changed and were not tested again, shows on the
dashboard's readiness strip instead of sending the user back into the wizard.

Example usage::

    from web.setup_state import get_setup_status, mark_connection_tested

    status = get_setup_status(app)
    # {'config': True, 'ssh_key': False, 'connection': False,
    #  'schedule': False, 'complete': False, 'has_remote_sources': True}

    mark_connection_tested("user@host")   # inside an application context
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote

import yaml
from flask import current_app

from backup_server.config_file import EMAIL_KEYS, REQUIRED_KEYS, email_addresses, task_cron

logger = logging.getLogger(__name__)

# Kept next to backup_config.yml, in the data folder
_STATE_FILE = "setup_state.json"
_LOCK_FILE = ".setup_state.lock"
# The user@host of every remote host whose connection test passed
_TESTED_HOSTS_KEY = "tested_hosts"
_COMPLETE_KEY = "complete"
# user@host:path, as in a remote store or a remote task source
_STORES = ("dir_backup_local", "dir_backup_remote")
_REMOTE_RE = re.compile(r"^([^@]+)@([^:/]+):(.*)$")


# ---------------------------------------------------------------------------
# Live filesystem checks
# ---------------------------------------------------------------------------


def _read_config(app) -> dict | None:
    """Parse ``backup_config.yml`` once, for all checks of one status request.

    Returns:
        dict | None: The parsed config, or None when it is missing, cannot be
        parsed or is not a mapping.
    """
    config_path = Path(app.config["CONFIG_PATH"])
    try:
        parsed = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, yaml.YAMLError):
        logger.warning("Cannot read %s", config_path, exc_info=True)
        return None
    return parsed if isinstance(parsed, dict) else None


def _check_config(parsed: dict | None) -> bool:
    """Return True if the config exists and has all required keys."""
    if parsed is None:
        return False
    required = REQUIRED_KEYS + (EMAIL_KEYS if email_addresses(parsed) else [])
    return all(k in parsed for k in required)


def _tasks(parsed: dict | None) -> list[dict]:
    tasks = (parsed or {}).get("tasks")
    return [t for t in tasks if isinstance(t, dict)] if isinstance(tasks, list) else []


def _check_ssh_key(app) -> bool:
    """Return True if at least one complete SSH keypair exists in SSH_KEY_DIR.

    A complete keypair has both a private key file and a corresponding
    ``.pub`` file.

    Args:
        app: The Flask application instance.

    Returns:
        bool: ``True`` when at least one valid keypair is found.
    """
    ssh_dir = Path(app.config["SSH_KEY_DIR"])
    return any(pub.with_suffix("").exists() for pub in ssh_dir.glob("*.pub"))


def _check_schedule(parsed: dict | None) -> bool:
    """Return True if at least one task runs by a schedule: its own, or the
    global one, as the scheduler reads them (``task_cron``)."""
    schedule = (parsed or {}).get("schedule")
    return any(task_cron(task, schedule) for task in _tasks(parsed))


def _has_remote_hosts(parsed: dict | None) -> bool:
    """Return True if the config reaches another machine over SSH: a remote
    store or a remote task source (``user@host:/path``). Without one the SSH
    key and connection steps are not required."""
    return bool(remote_locations(parsed))


def remote_locations(parsed: dict | None) -> list[dict]:
    """Every remote location in the config, the remote store first and then
    the remote task sources, one per ``user@host``: the first path seen for a
    host is kept.

    Returns:
        list[dict]: Entries with ``user``, ``host``, ``path`` and ``target``
        (``user@host``), in config order.
    """
    values = [(parsed or {}).get("dir_backup_remote", "")]
    values += [task.get("dir_source", "") for task in _tasks(parsed)]
    locations: dict[str, dict] = {}
    for value in values:
        m = _REMOTE_RE.match(str(value or "").strip())
        if m:
            user, host, path = m.groups()
            target = f"{user}@{host}"
            locations.setdefault(
                target, {"user": user, "host": host, "path": path, "target": target}
            )
    return list(locations.values())


def remote_hosts(parsed: dict | None) -> set[str]:
    """The ``user@host`` of every remote location in the config: the remote
    store and remote task sources. These are the hosts that must pass a
    connection test."""
    return {loc["target"] for loc in remote_locations(parsed)}


# ---------------------------------------------------------------------------
# Stored state
# ---------------------------------------------------------------------------


def _state_path(app) -> Path:
    return Path(app.config["CONFIG_PATH"]).parent / _STATE_FILE


def _read_state(app) -> dict:
    """The stored setup state; empty when there is none or it cannot be read."""
    try:
        state = json.loads(_state_path(app).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning("Cannot read %s; treating setup as not finished", _state_path(app))
        return {}
    return state if isinstance(state, dict) else {}


def _update_state(app, change) -> None:
    """Apply *change* to the stored setup state and write it back.

    *change* gets the current state, a dict it may modify. The file is
    written whole and renamed into place, under an exclusive lock on a lock
    file next to it, so concurrent updates, from threads or from processes,
    each see the other's result.

    Raises:
        OSError: When the state cannot be written; nothing is stored then.
    """
    path = _state_path(app)
    lock_fd = os.open(path.with_name(_LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        state = _read_state(app)
        before = json.dumps(state, sort_keys=True)
        change(state)
        if json.dumps(state, sort_keys=True) == before:
            return
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".setup_state-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(state, fh)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    finally:
        os.close(lock_fd)  # releases the lock


def mark_connection_tested(host: str) -> None:
    """Record that the connection test of *host* (``user@host``) passed.

    Only hosts in the current config are kept, so a test that ends after the
    config changed does not count for the new hosts. Call inside an app
    context.

    Raises:
        OSError: When the result cannot be stored.
    """
    app = current_app._get_current_object()

    def change(state: dict) -> None:
        current = remote_hosts(_read_config(app))
        tested = set(state.get(_TESTED_HOSTS_KEY) or []) | {host}
        state[_TESTED_HOSTS_KEY] = sorted(tested & current)

    _update_state(app, change)


def mark_setup_complete() -> None:
    """Record that setup is finished, when the user clicks "Finish setup"
    whether or not every check passes. Call inside an app context.

    Raises:
        OSError: When it cannot be stored.
    """
    app = current_app._get_current_object()
    _update_state(app, lambda state: state.update({_COMPLETE_KEY: True}))


def mark_setup_unfinished(app) -> None:
    """Record that setup starts again: the wizard writes a configuration that
    has no task yet, after a finished setup whose configuration was lost.

    Raises:
        OSError: When it cannot be stored.
    """
    if was_finished(app):
        _update_state(app, lambda state: state.update({_COMPLETE_KEY: False}))


def _has_run_before(app) -> bool:
    """True when the run history holds at least one backup run.

    A history that exists but cannot be read is logged, so a wizard that
    comes back after an upgrade can be explained; it counts as no runs.
    """
    db_path = Path(app.config["DB_PATH"])
    if not db_path.exists():
        return False
    # Read-only, through a URI: the path is quoted, as it may hold ? or #
    uri = f"file:{quote(str(db_path.resolve()))}?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True) as conn:
            return conn.execute("SELECT 1 FROM task_run LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        logger.warning(
            "Cannot read the run history %s to tell whether setup was finished before",
            db_path, exc_info=True,
        )
        return False


def _tasks_valid(parsed: dict | None) -> bool:
    """True when the task list can be run: a non-empty list of mappings, each
    with a name and a source, and no name used twice."""
    tasks = (parsed or {}).get("tasks")
    if not isinstance(tasks, list) or not tasks:
        return False
    if not all(isinstance(t, dict) and t.get("name") and t.get("dir_source") for t in tasks):
        return False
    names = [str(t["name"]) for t in tasks]
    return len(names) == len(set(names))


def _finished_before_upgrade(app, parsed: dict | None, config_ok: bool) -> bool:
    """Setup finished before its state was stored in the data folder.

    Installs from before 0.4 kept it in the browser session, so they have no
    ``setup_state.json``. A valid config with a task list that can be run,
    together with backups in the run history, shows that setup was done, so
    the wizard does not come back once after the upgrade. Stored on first
    sight, and only when there is no state file at all, checked again under
    the update's lock, so it never adds to a state another request has
    written meanwhile.

    Returns:
        bool: Whether setup counts as finished: stored now, or already marked
        finished in a state file that appeared meanwhile.
    """
    if not config_ok or _state_path(app).exists():
        return False
    if not _tasks_valid(parsed) or not _has_run_before(app):
        return False
    path = _state_path(app)
    outcome = {"finished": True}

    def change(state: dict) -> None:
        if path.exists():  # written by another request since the check above
            outcome["finished"] = bool(state.get(_COMPLETE_KEY))
            return
        state[_COMPLETE_KEY] = True

    try:
        _update_state(app, change)
    except OSError:
        logger.error("Cannot store that setup is finished", exc_info=True)
    return outcome["finished"]


def _untested_hosts(state: dict, parsed: dict | None) -> list[str]:
    """The remote hosts in the config that have not passed a connection test,
    sorted. A changed host counts as untested until it is tested, without
    having to clear anything when the config is saved."""
    return sorted(remote_hosts(parsed) - set(state.get(_TESTED_HOSTS_KEY) or []))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def tested_hosts(app) -> set[str]:
    """The ``user@host`` of every host whose connection test passed and that
    is still in the config."""
    return set(_read_state(app).get(_TESTED_HOSTS_KEY) or [])


def was_finished(app) -> bool:
    """Whether setup was finished once. Also while the configuration cannot be used, when
    ``is_setup_complete`` says no, as the wizard comes back for it."""
    return bool(_read_state(app).get(_COMPLETE_KEY))


def connection_targets(app) -> list[dict]:
    """The remote locations in the config, as :func:`remote_locations` gives
    them, each with ``tested``: whether its host passed a connection test."""
    tested = tested_hosts(app)
    locations = remote_locations(_read_config(app))
    return [{**loc, "tested": loc["target"] in tested} for loc in locations]


def get_setup_status(app) -> dict:
    """Compute and return the current setup readiness for all four steps.

    The config is read once, and every check is derived from that one read,
    so a config saved meanwhile cannot mix old and new answers. The
    ``ssh_key`` and ``connection`` checks are automatically satisfied when the
    config contains no remote sources.

    Setup is **complete** when the config is valid and either all four checks
    pass or setup was finished before: "Finish setup", all checks passing
    once, or, for an install from before the state file, backups in the run
    history. The last two are then stored.

    Args:
        app: The Flask application instance.

    Returns:
        dict: A mapping with boolean values for each step key (``stores``: both
        are filled in, ``tasks``: there is one that can run) plus ``config``
        (bool: the file has what every configuration needs),
        ``complete`` (bool), ``has_remote_sources`` (bool: the config has a
        remote host, a remote store or a remote task source) and
        ``untested_hosts``: the ``user@host`` of each remote host that has not
        passed a connection test, sorted.

        Example::

            {
                'config': True,
                'stores': True,
                'tasks': True,
                'ssh_key': True,
                'connection': False,
                'schedule': False,
                'complete': False,
                'has_remote_sources': True,
                'untested_hosts': ['user@host'],
            }
    """
    parsed = _read_config(app)
    state = _read_state(app)
    has_remote = _has_remote_hosts(parsed)
    config_ok = _check_config(parsed)
    ssh_ok = _check_ssh_key(app) if has_remote else True
    schedule_ok = _check_schedule(parsed)
    untested = _untested_hosts(state, parsed) if has_remote else []
    connection_ok = not untested

    all_checks_pass = config_ok and ssh_ok and connection_ok and schedule_ok
    finished = bool(state.get(_COMPLETE_KEY)) or _finished_before_upgrade(app, parsed, config_ok)
    if all_checks_pass and not finished:
        try:
            _update_state(app, lambda s: s.update({_COMPLETE_KEY: True}))
        except OSError:
            # Complete now anyway; stored the next time it can be
            logger.error("Cannot store that setup is finished", exc_info=True)
    # Without a valid config nothing can run, so the wizard comes back for it
    complete = config_ok and (all_checks_pass or finished)

    return {
        "config": config_ok,
        "stores": config_ok and all(str((parsed or {}).get(key) or "").strip() for key in _STORES),
        "tasks": config_ok and _tasks_valid(parsed),
        "ssh_key": ssh_ok,
        "connection": connection_ok,
        "schedule": schedule_ok,
        "complete": complete,
        "has_remote_sources": has_remote,
        "untested_hosts": untested,
    }


def is_setup_complete(app) -> bool:
    """Return True when setup is considered finished.

    This is a convenience wrapper around :func:`get_setup_status` for use
    in route decorators and the application factory.

    Args:
        app: The Flask application instance.

    Returns:
        bool: ``True`` if setup is fully complete.
    """
    return get_setup_status(app)["complete"]
