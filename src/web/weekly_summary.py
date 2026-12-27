"""Sending the weekly summary, when ``email_when`` is ``weekly``.

Every few minutes a job looks whether a summary is due: the last moment of
``email_summary_day`` at ``email_summary_time`` (Monday 08:00 by default) that
has passed, and no summary was sent since. So a summary is not lost when the
server was down at that moment, or the mail server did not answer: it goes
out at the next check. The configuration is read at each check, so a change
of the choice, the day or the time needs no restart.

The first check after the choice is made only starts counting: the first
summary, at the next moment, covers the time since the choice. Each one after
covers the time since the one before, and at most the week before its moment.
"""

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

from backup_server.config_file import (
    DEFAULT_SUMMARY_DAY,
    DEFAULT_SUMMARY_TIME,
    WEEKDAYS,
    summary_time,
)
from backup_server.database import LogDB
from backup_server.language import of_config, speaking
from backup_server.mail_server import MailSettingsError
from backup_server.notify import email_failed, notify
from backup_server.weekly_summary import send_summary
from web.clock import server_zone
from web.config_file import read_config
from web.mail import configured_server, notify_settings

logger = logging.getLogger(__name__)

_JOB = "weekly_summary"
CHECK_MINUTES = 5
# After a summary that could not be sent, wait this long before the next try,
# so a mail server that is down does not fill the log every few minutes.
RETRY_SECONDS = 3600
_WEEK = timedelta(days=7)

_retry_after = 0.0
# The moment of the last summary a notification said could not be emailed: it
# is said once, not at every new try
_notified_moment = 0.0


def start_summary(app, sched) -> None:
    """Check for a due summary every few minutes."""
    sched.add_job(
        check_summary, "interval", minutes=CHECK_MINUTES, args=[app],
        id=_JOB, replace_existing=True,
    )


def last_moment(day: str, hour: int, minute: int, now: datetime) -> datetime:
    """The last moment of *day* at *hour*:*minute* that is not after *now*.

    Args:
        now: A time with its time zone; the result is in the same zone, at
            the wall-clock time, also across a change to or from summer time.
    """
    days_back = (now.weekday() - WEEKDAYS.index(day)) % 7
    moment = (now - timedelta(days=days_back)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    return moment - _WEEK if moment > now else moment


def check_summary(app, now: float | None = None) -> bool:
    """Send the weekly summary when one is due.

    Args:
        app: The Flask application.
        now: The time to check at (Unix time); the current time by default.

    Returns:
        bool: True when a summary was sent.
    """
    global _retry_after
    now = time.time() if now is None else now
    config = read_config(app)
    if config.get("email_when") != "weekly":
        return False
    day = str(config.get("email_summary_day", DEFAULT_SUMMARY_DAY)).lower()
    at = summary_time(config.get("email_summary_time", DEFAULT_SUMMARY_TIME))
    if day not in WEEKDAYS or at is None or not config.get("email_sender") \
            or not config.get("email_report"):
        return False  # the config editor names what is wrong
    moment = last_moment(day, *at, datetime.fromtimestamp(now, server_zone())).timestamp()

    with LogDB(str(Path(app.config["DB_PATH"]))) as db:
        last = db.last_summary()
        if last is None:
            db.set_last_summary(now)
            logger.info("Weekly summaries start; the first covers the time from now")
            return False
        if last >= moment or now < _retry_after:
            return False
        try:
            server = configured_server(app, str(config["email_sender"]))
        except MailSettingsError as exc:
            logger.error("Could not send the weekly summary: %s", exc)
            _not_sent(app, config, now, moment)
            return False
        start = max(last, moment - _WEEK.total_seconds())
        if not send_summary(db, config, server.send, start, now):
            _not_sent(app, config, now, moment)
            return False
        db.set_last_summary(now)
        _retry_after = 0.0
        return True


def _not_sent(app, config: dict, now: float, moment: float) -> None:
    """The summary of *moment* could not be sent: try again later, and say so
    once with a notification."""
    global _retry_after, _notified_moment
    _retry_after = now + RETRY_SECONDS
    if _notified_moment == moment:
        return
    with speaking(of_config(config)):
        note = email_failed("summary")
    if notify(notify_settings(app), note):
        _notified_moment = moment
