"""The copy of the settings on the remote store (``backup_server.settings_copy``), sent after a
change of the configuration in the web UI. Nobody waits for it: it goes in a thread of its own,
and what goes wrong is kept for the pages and tried again by the next run.
"""

import logging
import threading
from pathlib import Path

from backup_server import settings_copy
from web.config_file import read_config

logger = logging.getLogger(__name__)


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

    def wait(self, timeout: float) -> None:
        """Until nothing is being sent, for the tests."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)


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
