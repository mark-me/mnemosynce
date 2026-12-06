"""Setup state: whether the wizard is finished.

Determines whether the four setup prerequisites have been met. Two facts that
cannot be derived from the filesystem, that a connection test passed and that
setup was finished, are kept in ``setup_state.json`` next to
``backup_config.yml`` in the data folder, so they hold for every browser and
survive logging in again and restarting the server.

The four checks are:

1. **config** — ``backup_config.yml`` exists and passes structural validation.
2. **ssh_key** — at least one ed25519 keypair exists in ``SSH_KEY_DIR``.
   Automatically satisfied when the config has no remote sources.
3. **connection** — an SSH or email test has passed since the remote hosts
   last changed. Automatically satisfied when the config has no remote sources.
4. **schedule** — a schedule has been saved and enabled.

Setup is **complete** when the config is valid and either all four checks
pass or setup was finished before: the user clicked "Finish setup", or all
checks passed once. A finished setup stays finished; a check that fails later,
such as remote hosts that changed and were not tested again, shows on the
dashboard's readiness strip instead of sending the user back into the wizard.

Example usage::

    from web.setup_state import get_setup_status, mark_connection_tested

    status = get_setup_status(app)
    # {'config': True, 'ssh_key': False, 'connection': False,
    #  'schedule': False, 'complete': False, 'has_remote_sources': True}

    mark_connection_tested()   # call inside an application context
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from pathlib import Path

import yaml
from flask import current_app

logger = logging.getLogger(__name__)

# Kept next to backup_config.yml, in the data folder
_STATE_FILE = "setup_state.json"
_CONNECTION_KEY = "connection_tested"
_COMPLETE_KEY = "complete"
# Request threads update the file one at a time
_state_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Live filesystem checks
# ---------------------------------------------------------------------------


def _check_config(app) -> bool:
    """Return True if the backup configuration file exists and is structurally valid.

    Args:
        app: The Flask application instance.

    Returns:
        bool: ``True`` when the config file exists and contains all required keys.
    """
    config_path = Path(app.config["CONFIG_PATH"])
    if not config_path.exists():
        return False
    try:
        with config_path.open(encoding="utf-8") as fh:
            parsed = yaml.safe_load(fh)
        required = [
            "dir_backup_local",
            "dir_backup_remote",
            "email_sender",
            "email_report",
            "tasks",
        ]
        return isinstance(parsed, dict) and all(k in parsed for k in required)
    except Exception:
        return False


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


def _check_schedule(app) -> bool:
    """Return True if at least one task has an enabled schedule in backup_config.yml.

    This checks both the global schedule and any per-task overrides.

    Args:
        app: The Flask application instance.

    Returns:
        bool: ``True`` when at least one task will run automatically.
    """
    config_path = Path(app.config["CONFIG_PATH"])
    if not config_path.exists():
        return False
    try:
        parsed = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        global_sched = parsed.get("schedule") or {}
        global_enabled = bool(global_sched.get("enabled")) and bool(global_sched.get("cron"))
        tasks = parsed.get("tasks", []) if isinstance(parsed, dict) else []
        for task in tasks:
            task_sched = task.get("schedule") or {}
            if task_sched.get("enabled") and task_sched.get("cron"):
                return True
        return global_enabled and bool(tasks)
    except Exception:
        return False


def _has_remote_sources(app) -> bool:
    """Return True if any backup task source path is a remote SSH address.

    A remote source contains ``@`` (e.g. ``user@host:/path``).  When no
    remote sources are present the SSH key and connection-test steps are not
    required and are skipped automatically in the wizard.

    Args:
        app: The Flask application instance.

    Returns:
        bool: ``True`` when at least one task has a remote ``dir_source``.
    """
    config_path = Path(app.config["CONFIG_PATH"])
    if not config_path.exists():
        return False
    try:
        with config_path.open(encoding="utf-8") as fh:
            parsed = yaml.safe_load(fh)
        tasks = parsed.get("tasks", []) if isinstance(parsed, dict) else []
        return any(
            "@" in str(task.get("dir_source", ""))
            for task in tasks
            if isinstance(task, dict)
        )
    except Exception:
        return False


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


def _set_state(app, key: str, value: bool) -> None:
    """Store *key* in the setup state, written whole and renamed into place."""
    path = _state_path(app)
    with _state_lock:
        state = _read_state(app)
        if state.get(key) is value:
            return
        state[key] = value
        try:
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".setup_state-")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(state, fh)
            os.replace(tmp, path)
        except OSError:
            logger.error("Cannot write %s", path, exc_info=True)


def mark_connection_tested() -> None:
    """Record that a connection test has passed. Call inside an app context."""
    _set_state(current_app, _CONNECTION_KEY, True)


def clear_connection_tested() -> None:
    """Forget that a connection test passed.

    Called when the config is saved with changed remote hosts, so the
    connections are tested again. Setup stays finished: the dashboard's
    readiness strip shows the untested connection.
    """
    _set_state(current_app, _CONNECTION_KEY, False)


def mark_setup_complete() -> None:
    """Record that setup is finished, when the user clicks "Finish setup"
    whether or not every check passes. Call inside an app context."""
    _set_state(current_app, _COMPLETE_KEY, True)


def _connection_tested(app) -> bool:
    return bool(_read_state(app).get(_CONNECTION_KEY))


def _finished_before(app) -> bool:
    return bool(_read_state(app).get(_COMPLETE_KEY))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_setup_status(app) -> dict:
    """Compute and return the current setup readiness for all four steps.

    Each step is evaluated from the filesystem and the stored setup state.
    The ``ssh_key`` and ``connection`` checks are automatically satisfied
    when the config contains no remote sources.

    Setup is **complete** when the config is valid and either all four checks
    pass or setup was finished before ("Finish setup", or all checks passing
    once, which is then stored).

    Args:
        app: The Flask application instance.

    Returns:
        dict: A mapping with boolean values for each step key plus two extra
        keys — ``complete`` (bool) and ``has_remote_sources`` (bool).

        Example::

            {
                'config': True,
                'ssh_key': True,
                'connection': False,
                'schedule': False,
                'complete': False,
                'has_remote_sources': True,
            }
    """
    has_remote = _has_remote_sources(app)
    config_ok = _check_config(app)
    ssh_ok = _check_ssh_key(app) if has_remote else True
    schedule_ok = _check_schedule(app)
    connection_ok = _connection_tested(app) if has_remote else True

    all_checks_pass = config_ok and ssh_ok and connection_ok and schedule_ok
    if all_checks_pass and not _finished_before(app):
        _set_state(app, _COMPLETE_KEY, True)
        finished = True
    else:
        finished = _finished_before(app)
    # Without a valid config nothing can run, so the wizard comes back for it
    complete = config_ok and (all_checks_pass or finished)

    return {
        "config": config_ok,
        "ssh_key": ssh_ok,
        "connection": connection_ok,
        "schedule": schedule_ok,
        "complete": complete,
        "has_remote_sources": has_remote,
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
