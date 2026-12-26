"""The time zone of the server, for schedules and for every time the web UI shows.

The zone is the one the rest of the process uses too, such as ``date`` in the
backup scripts for the snapshot's date: ``TZ`` when it is set, otherwise the
system's (``/etc/localtime``), otherwise UTC. The Docker image has no
``/etc/localtime``, so a container without ``TZ`` runs in UTC, as all versions
before this one did.
"""

import logging
from datetime import UTC, datetime, tzinfo
from functools import cache

import tzlocal

from web import i18n

logger = logging.getLogger(__name__)

_UTC_NAMES = ("Etc/UTC", "Etc/UCT", "Etc/Universal", "Etc/Zulu", "UCT", "Zulu")


@cache
def server_zone() -> tzinfo:
    """The server's time zone; UTC when it is not set or not known.

    Read once: the zone of a running process does not change. tzlocal keeps
    a cache of its own, which is skipped, so that this cache is the only one.
    """
    try:
        return tzlocal.reload_localzone()
    except Exception as exc:  # an unknown TZ, or a broken /etc/localtime
        logger.warning("The time zone could not be read (%s); using UTC", exc)
        return UTC


def zone_name() -> str:
    """The name of the server's time zone, such as ``Europe/Amsterdam`` or ``UTC``."""
    zone = server_zone()
    name = getattr(zone, "key", None) or str(zone)
    # A container without TZ reports Etc/UTC
    return "UTC" if name in _UTC_NAMES else name


def local_time(unix: float) -> datetime:
    """A Unix timestamp as a time in the server's time zone."""
    return datetime.fromtimestamp(unix, tz=server_zone())


def show(moment: datetime, seconds: bool = False, weekday: bool = False) -> str:
    """A time in the server's time zone, as is usual in the language of the page,
    followed by the zone's abbreviation, and after the day of the week with *weekday*.

    The abbreviation says whether summer time applies, such as ``CET`` or
    ``CEST``, so a time is never ambiguous.
    """
    local = moment.astimezone(server_zone())
    day = f"{i18n.weekday(local.weekday(), short=True)} " if weekday else ""
    return f"{day}{i18n.moment(local, seconds)} {local.strftime('%Z')}"


def show_time(moment: datetime, seconds: bool = True) -> str:
    """The time of day in the server's time zone, with the zone: ``21:40:05 CET``."""
    return moment.astimezone(server_zone()).strftime("%H:%M:%S %Z" if seconds else "%H:%M %Z")


def show_unix(unix: float, seconds: bool = False) -> str:
    """A Unix timestamp shown as ``show`` shows a time."""
    return show(local_time(unix), seconds)
