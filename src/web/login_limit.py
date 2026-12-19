"""A limit on failed logins, against guessing the password.

After ``MAX_FAILURES`` failed logins from one client, logins from it are refused
for a while, also with the right password: one minute, doubling with every
further failure up to fifteen minutes. A failure counts until fifteen minutes
after the one before it; a login that succeeds clears the count.

A client is its IP address. Behind a reverse proxy that is the proxy's, so all
clients share one count, unless ``TRUSTED_PROXIES`` says how many proxies are
in front: the app then takes the address the nearest of them passed on (see
``web.app``). The counts are kept in memory, in the one worker process the app
runs in, and start again when it restarts.
"""

import threading
import time

MAX_FAILURES = 5
FIRST_BLOCK = 60  # seconds
LONGEST_BLOCK = 15 * 60
FORGET_AFTER = 15 * 60
# Clients counted at most, so a flood of addresses cannot fill the memory
MAX_CLIENTS = 10_000


class LoginLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        # client -> (failures, time of the last failure, blocked until)
        self._clients: dict[str, tuple[int, float, float]] = {}

    def _forget_old(self, now: float) -> None:
        for client, (_, last, until) in list(self._clients.items()):
            if now - last > FORGET_AFTER and now >= until:
                del self._clients[client]

    def blocked_for(self, client: str) -> int:
        """Seconds until *client* may try again; 0 when it may now."""
        with self._lock:
            entry = self._clients.get(client)
            if not entry:
                return 0
            return max(0, int(entry[2] - self._clock() + 0.999))

    def failed(self, client: str) -> None:
        """Counts a failed login of *client*, and blocks it from the fifth on."""
        now = self._clock()
        with self._lock:
            self._forget_old(now)
            failures, last, until = self._clients.get(client, (0, now, 0.0))
            if now - last > FORGET_AFTER:
                failures = 0
            failures += 1
            if failures >= MAX_FAILURES:
                doublings = min(failures - MAX_FAILURES, 10)  # 60 s * 2**10 > the longest
                until = now + min(FIRST_BLOCK * 2**doublings, LONGEST_BLOCK)
            if client not in self._clients and len(self._clients) >= MAX_CLIENTS:
                oldest = min(self._clients, key=lambda c: self._clients[c][1])
                del self._clients[oldest]
            self._clients[client] = (failures, now, until)

    def reset(self) -> None:
        """Forgets every count, for the tests."""
        with self._lock:
            self._clients.clear()

    def succeeded(self, client: str) -> None:
        """Clears the count of *client* after a login that succeeded."""
        with self._lock:
            self._clients.pop(client, None)


limiter = LoginLimiter()
