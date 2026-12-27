"""The two stores and the tasks, as the configuration names them, for the pages with snapshots."""

from pathlib import Path

from flask import current_app

from backup_server.database import LogDB
from backup_server.store_marker import MARKER
from web.config_file import read_config


def _store(setting: str) -> str:
    store = read_config(current_app).get(setting)
    return store if isinstance(store, str) else ""


def local_store() -> Path | None:
    """The folder of the local store; None without one in the configuration."""
    store = _store("dir_backup_local")
    return Path(store) if store else None


def remote_store() -> str:
    """The remote store as the configuration has it, ``""`` without one."""
    return _store("dir_backup_remote")


def task_names() -> list[str]:
    """The names of the tasks in the configuration."""
    return [t["name"] for t in read_config(current_app).get("tasks") or []
            if isinstance(t, dict) and isinstance(t.get("name"), str)]


def ssh_config() -> Path | None:
    """The SSH settings of the backups (``backup_server.main``); None where there are none."""
    config = Path(current_app.config["SSH_CONFIG_PATH"])
    return config if config.is_file() else None


def is_gone(store: Path) -> bool:
    """Whether the local store was in use and is not there now, such as a drive that is not
    mounted (``backup_server.store_marker``)."""
    db = Path(current_app.config["DB_PATH"])
    if not db.exists():
        return False
    with LogDB(str(db)) as log_db:
        known = log_db.store_marker(str(store))
    return bool(known["dt_missing"] or (known["marked"] and not (store / MARKER).is_file()))
