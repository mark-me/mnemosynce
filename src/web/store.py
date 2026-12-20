"""The stores, local and remote: how full they are, how fast they fill, and
the warning ahead.

Each count of a task's space (``backup_server.space``) also writes down the
size and free space of the file system the store is on: the local store's
after every backup, the remote store's after every sync that succeeded, as
far as ``df`` there could tell. From those of the last ``WINDOW_DAYS`` days,
``store()`` works out the pace: a straight
line through the free space over time, so the space retention frees now and
then is taken into account. At that pace it says about when the store is full.
Other data on the same file system counts too: it fills the same disk. Only
the counts of a file system of the same size as the last count's are used, so
a store moved to another disk starts a new pace.

When a store would be full within ``store_warning_days`` (two weeks by
default), the dashboard warns, and a job that checks every hour
(``check_store``) emails ``email_report`` and ``email_admin``: when the warning
begins, every three days while it lasts, and once when it is over, as the
warning when backups stopped does; for each store on its own.
"""

import logging
import math
import time
from pathlib import Path

from backup_server.config_file import DEFAULT_STORE_WARNING_DAYS
from backup_server.database import LOCAL, REMOTE, LogDB
from backup_server.email_report import send_message
from backup_server.mail_server import MailSettingsError
from backup_server.store_warning import compose
from web.clock import show_unix
from web.dashboard_data import format_bytes
from web.mail import configured_server, read_config

logger = logging.getLogger(__name__)

_JOB = "store_check"
CHECK_MINUTES = 60
REPEAT_SECONDS = 3 * 86400
WINDOW_DAYS = 30
# A pace needs counts over at least this many days: one night's growth says
# little about the next weeks
MIN_HISTORY_DAYS = 2
_DAY = 86400.0


def start_store_check(app, sched) -> None:
    """Check every hour whether a store will soon be full."""
    sched.add_job(
        check_store, "interval", minutes=CHECK_MINUTES, args=[app],
        id=_JOB, replace_existing=True,
    )


def _fill_per_day(samples: list[tuple[float, int, int]]) -> float | None:
    """How many bytes a day the free space goes down: the slope of a straight
    line through it (least squares); None with less than ``MIN_HISTORY_DAYS``
    of counts."""
    if len(samples) < 2 or samples[-1][0] - samples[0][0] < MIN_HISTORY_DAYS * _DAY:
        return None
    times = [s[0] / _DAY for s in samples]
    frees = [float(s[2]) for s in samples]
    mean_t, mean_f = sum(times) / len(times), sum(frees) / len(frees)
    var = sum((t - mean_t) ** 2 for t in times)
    if var == 0:
        return None
    slope = sum((t - mean_t) * (f - mean_f) for t, f in zip(times, frees, strict=True)) / var
    return -slope


def local_store(app, now: float | None = None) -> dict | None:
    """The local store as the last counts found it (see ``store``)."""
    return store(app, LOCAL, now)


def remote_store(app, now: float | None = None) -> dict | None:
    """The remote store as the last counts found it (see ``store``)."""
    return store(app, REMOTE, now)


def store(app, which: str, now: float | None = None) -> dict | None:
    """The store *which* (``LOCAL`` or ``REMOTE``) as the last counts found it.

    Returns:
        None before the first count of its size. Otherwise ``which``,
        ``size``, ``free``,
        ``backups`` (what the tasks in the configuration take), ``other``
        (the rest of the file system's used space), ``pace`` (bytes a day,
        None without enough history, 0 or less when it does not fill up),
        ``days_left`` (whole days until full at that pace, or None),
        ``uncounted`` (the configured tasks whose last count missed a
        figure, as only the remote store's can), ``limit``
        (``store_warning_days``), ``warning`` (whether it is full within the
        limit), ``counted`` (when it was last counted), and each
        of these as display text: ``size_text``, ``free_text`` and so on.
    """
    now = time.time() if now is None else now
    db_path = Path(app.config["DB_PATH"])
    if not db_path.exists():
        return None
    config = read_config(app)
    with LogDB(str(db_path)) as db:
        samples = db.store_samples(now - WINDOW_DAYS * _DAY, which)
        spaces = db.last_space(which)
    if not samples:
        return None
    counted, size, free = samples[-1]
    # Only the counts of this file system: after a move to another disk, the
    # old disk's free space says nothing about the new one's pace
    samples = [s for s in samples if s[1] == size]
    tasks = {t.get("name") for t in config.get("tasks") or [] if isinstance(t, dict)}
    # A task whose space the remote could not count adds nothing
    backups = sum(s["used"] or 0 for task, s in spaces.items() if task in tasks)
    other = max(0, size - free - backups)
    # The tasks whose last count on the store missed a figure (remote only)
    uncounted = sorted(task for task, s in spaces.items()
                       if task in tasks and s.get("errors"))
    pace = _fill_per_day(samples)
    days_left = math.floor(free / pace) if pace and pace > 0 else None
    limit = config.get("store_warning_days", DEFAULT_STORE_WARNING_DAYS)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        limit = DEFAULT_STORE_WARNING_DAYS
    return {
        "which": which, "uncounted": uncounted,
        "size": size, "free": free, "backups": backups, "other": other,
        "pace": pace, "days_left": days_left, "limit": limit,
        "warning": days_left is not None and days_left <= limit,
        "counted": show_unix(counted), "window_days": WINDOW_DAYS,
        "size_text": format_bytes(size), "free_text": format_bytes(free),
        "backups_text": format_bytes(backups), "other_text": format_bytes(other),
        "pace_text": format_bytes(round(pace)) if pace and pace > 0 else "",
        "used_share": round(100 * (size - free) / size) if size else 0,
        "backups_share": round(100 * backups / size, 1) if size else 0,
        "other_share": round(100 * other / size, 1) if size else 0,
    }


def check_store(app, now: float | None = None) -> bool:
    """Check the local store, then the remote store (see ``check_one``).

    Returns:
        bool: True when an email was sent.
    """
    now = time.time() if now is None else now
    sent = False
    for which in (LOCAL, REMOTE):
        sent = check_one(app, which, now) or sent
    return sent


def check_one(app, which: str, now: float | None = None) -> bool:
    """Email when the store *which* goes within its limit of full, every three
    days while it stays so, and once when it has room again. When the email
    cannot be sent nothing is marked, so the next check tries again.

    Returns:
        bool: True when an email was sent.
    """
    now = time.time() if now is None else now
    found = store(app, which, now)
    db_path = Path(app.config["DB_PATH"])
    if found is None:
        return False
    with LogDB(str(db_path)) as db:
        dt_warned, dt_emailed = db.store_warning(which)
        if found["warning"]:
            if dt_warned is not None and dt_emailed is not None \
                    and now - dt_emailed < REPEAT_SECONDS:
                return False
            if not _email(app, which, found):
                return False
            db.set_store_warning(dt_warned or now, now, which)
            return True
        if dt_warned is None:
            return False
        if not _email(app, which, None):
            return False
        db.set_store_warning(None, None, which)
        return True


def _email(app, which: str, found: dict | None) -> bool:
    """Send the email that the store *which* fills up (*found*) or has room
    again (None); True when it was sent."""
    config = read_config(app)
    sender, report = config.get("email_sender"), config.get("email_report")
    if not sender or not report:
        logger.error("Cannot email about the %s store: email_sender or email_report is not set",
                     which)
        return False
    try:
        server = configured_server(app, str(sender))
    except MailSettingsError as exc:
        logger.error("Could not email about the %s store: %s", which, exc)
        return False
    recipients = [str(report)]
    admin = config.get("email_admin")
    if admin and admin != report:
        recipients.append(str(admin))
    message = compose(which, found, str(sender), recipients)
    return send_message(server.send, str(sender), recipients, message.as_string(),
                        f"the {which} store")
