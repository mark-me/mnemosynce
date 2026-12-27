"""The copy of the settings on the remote store (``backup_server.settings_copy``): sending one
from the web UI, and what the pages say of it.

A copy goes in a thread of its own. After a change of the configuration nobody waits for it: what
goes wrong is kept for the pages, and tried again by the next run.
"""

import logging
import os
import shlex
import threading
from pathlib import Path

from backup_server import settings_copy
from backup_server.database import LogDB
from backup_server.remote import remote
from config import key_hosts
from web.clock import show_unix
from web.config_file import read_config, tasks_of
from web.dashboard_data import format_bytes
from web.messages import stored

logger = logging.getLogger(__name__)

#: How many days the copy may be older than the last backup before the dashboard says so
MAX_BEHIND_DAYS = 7
#: What Mnemosynce is started with, and no export holds. Only the names are ever shown
_ENVIRONMENT = ("SECRET_KEY", "ADMIN_USER", "ADMIN_PASSWORD", "TZ", "TRUSTED_PROXIES", "WEB_URL",
                "SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "SMTP_USER", "SMTP_PASSWORD",
                "SMTP_PASSWORD_FILE", "SMTP_LOGIN", "GMAIL_ADDRESS", "GMAIL_PASSWORD",
                "GMAIL_PASSWORD_FILE", "NOTIFY_SERVICE", "NOTIFY_URL", "NOTIFY_URL_FILE",
                "NOTIFY_TOKEN", "NOTIFY_TOKEN_FILE")


class _Sender:
    """One thread at a time. A change while a copy is being sent makes one more after it, and not
    one for each change."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._again = False

    def ask(self, app) -> None:
        """Send a copy soon."""
        with self._lock:
            if self._thread is not None:
                self._again = True
                return
            self._thread = threading.Thread(target=self._work, args=(app,), daemon=True,
                                            name="settings-copy")
            self._thread.start()

    def _work(self, app) -> None:
        while True:
            try:
                settings_copy.make(server(app), read_config(app))
            except Exception:
                logger.exception("The copy of the settings stopped on an error")
            with self._lock:
                if not self._again:
                    self._thread = None
                    return
                self._again = False

    def wait(self, timeout: float) -> bool:
        """Wait until nothing is being sent, *timeout* seconds at most; whether that is so."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return thread is None or not thread.is_alive()


sender = _Sender()


def server(app) -> settings_copy.Server:
    """Where the files of this server are."""
    cfg = app.config
    return settings_copy.Server(Path(cfg["CONFIG_PATH"]), Path(cfg["SSH_KEY_DIR"]),
                                Path(cfg["DB_PATH"]))


def after_change(app) -> None:
    """The configuration changed: send a copy, when there is to be one."""
    if settings_copy.load(server(app).data) is not None:
        sender.ask(app)


def _store(app) -> str:
    store = read_config(app).get("dir_backup_remote")
    return store if isinstance(store, str) else ""


def shown(app) -> dict | None:
    """The copy, for the page: what there is, and what a person needs on the day this server is
    gone. None without a remote store. The password and the key are not in it."""
    store = _store(app)
    if not store:
        return None
    data = server(app).data
    kept = settings_copy.load(data)
    if kept is None:
        return {"chosen": False, "without": settings_copy.is_without(data),
                "server": settings_copy.server_name()}
    there = remote(store)
    place = f"{store.rstrip('/')}/{kept.name}"
    made = kept.made if kept.store == store else None
    return {
        "chosen": True, "name": kept.name, "place": place,
        "made": show_unix(made) if made else None,
        "size": format_bytes(kept.size) if made else None,
        "error": stored(kept.error) or None,
        "old_password": kept.replaces and made is not None,
        "machine": there.host if there else None, "user": there.user if there else None,
        "folder": there.path if there else store,
        "command": f"{'scp' if there else 'cp'} {shlex.quote(place)} .",
        "environment": [name for name in _ENVIRONMENT if os.environ.get(name)],
        "mounted_keys": [str(path) for path in key_hosts.mounted_keys()],
    }


def warning(app) -> dict | None:
    """What the dashboard says: ``kind`` is ``none`` while no password was chosen, ``missing`` when
    there is no copy in the remote store yet, and ``old`` when it is behind the backups; with
    ``error`` and ``made``. None when all is well, or a person wants no copy."""
    here = server(app)
    store = _store(app)
    if not store or settings_copy.is_without(here.data):
        return None
    kept = settings_copy.load(here.data)
    if kept is None:
        return {"kind": "none"}
    error = stored(kept.error) or None
    if kept.made is None or kept.store != store:
        return {"kind": "missing", "error": error}
    if _last_backup(app, here.db) - kept.made <= MAX_BEHIND_DAYS * 86400:
        return None
    return {"kind": "old", "error": error, "made": show_unix(kept.made)}


def _last_backup(app, db: Path) -> float:
    """When the last good backup of a task in the configuration ended; 0 without one."""
    if not db.exists():
        return 0
    with LogDB(db) as log_db:
        ended = log_db.get_tasks_last_success()
    return max((ended[task["name"]] for task in tasks_of(read_config(app))
                if ended.get(task.get("name"))), default=0)
