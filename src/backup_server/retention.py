"""Which snapshots are kept, and until when: the only place with the rules.

A policy says how many days, weeks, months and years count, this one included. A snapshot is
kept when it is one of the last days (``daily``), or the first of one of the last weeks
(``weekly``), months (``monthly``) or years (``yearly``). A period without a backup counts too.

The pages use ``retention()``. ``delete_old_backups.sh`` runs this file with the snapshots there
are on stdin, and removes what it does not print. It runs it by itself, so this file uses nothing
of the rest of Mnemosynce::

    ls | python3 -I retention.py [<daily> <weekly> <monthly> <yearly>]
"""

import re
import sys
from dataclasses import asdict, dataclass, fields
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

# A snapshot folder is named after its date; anything else in the task folder,
# such as a backup in progress, is not a snapshot (see backup.sh)
SNAPSHOT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ----------------------------------------------------------------------------
# The policy
# ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Policy:
    """How many days, weeks, months and years count, this one included; 0 for none."""

    daily: int = 7
    weekly: int = 5
    monthly: int = 13
    yearly: int = 6

    def as_args(self) -> list[str]:
        """As ``delete_old_backups.sh`` takes it."""
        return [str(count) for count in asdict(self).values()]


RULES = tuple(f.name for f in fields(Policy))
# The snapshot a backup just made always stays
LEAST = {rule: 1 if rule == "daily" else 0 for rule in RULES}


def is_count(rule: str, value) -> bool:
    """Whether *value* can be the number of *rule*: a whole number, and at least one day."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= LEAST[rule]


def policy_of(config: dict, task: dict | None = None) -> Policy:
    """The policy of *task*: number by number its own ``retention``, else that of *config*, else
    the default. A number that cannot be used counts as not set: the engine refuses it before
    it removes anything, and a page has to show something."""
    found = {}
    for settings in (config, task):
        own = settings.get("retention") if isinstance(settings, dict) else None
        if isinstance(own, dict):
            found |= {rule: own[rule] for rule in RULES if is_count(rule, own.get(rule))}
    return Policy(**found)


# ----------------------------------------------------------------------------
# Which rule keeps a snapshot, and until when
# ----------------------------------------------------------------------------


def _dates(names: list[str]) -> list[str]:
    return sorted(n for n in names if SNAPSHOT_RE.match(n))


def _day(name: str) -> date | None:
    """The day of a snapshot; None for a folder that only looks like a date."""
    try:
        return date.fromisoformat(name)
    except ValueError:
        return None


def _monday(day: date) -> date:
    """The Monday of the week *day* is in."""
    return day - timedelta(days=day.weekday())


def _periods_ago(rule: str, name: str, today: date) -> int | None:
    """How many days, weeks, months or years before that of *today* the snapshot is from; below
    0 for one after it, None when its name is no date."""
    if rule == "yearly":
        return today.year - int(name[:4])
    if (day := _day(name)) is None:
        return None
    if rule == "monthly":
        return 12 * (today.year - day.year) + today.month - day.month
    if rule == "weekly":
        return (_monday(today) - _monday(day)).days // 7
    return (today - day).days


def kept_by(names: list[str], policy: Policy | None = None,
            today: date | None = None) -> dict[str, list[str]]:
    """The rules that keep each snapshot.

    Args:
        names: The snapshot names, dates such as ``2026-12-16``.
        policy: The policy of the task; the defaults without one.
        today: The day retention runs; today by default.

    Returns:
        Per name the rules that keep it, in the order yearly, monthly, weekly, daily; an empty
        list for a snapshot the next retention removes. One dated after today, as there are
        when the clock is behind, counts as one of the last days.
    """
    policy, today = policy or Policy(), today or date.today()
    rules: dict[str, list[str]] = {n: [] for n in names}
    for rule in reversed(RULES):
        first_only, had = rule != "daily", set()
        for name in _dates(names):
            ago = _periods_ago(rule, name, today)
            if rule == "daily" and name > today.isoformat():
                rules[name].append(rule)
            elif ago is not None and 0 <= ago < getattr(policy, rule) \
                    and not (first_only and ago in had):
                rules[name].append(rule)
                had.add(ago)
    return rules


def _last_of_month(year: int, month: int) -> date:
    """The last day of a month, where ``month`` may run past 12."""
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return following - timedelta(days=1)


def _kept_until(name: str, rule: str, count: int) -> date:
    """The last day *rule* keeps the snapshot, when *count* of its periods count."""
    try:
        day = date.fromisoformat(name)
        if rule == "daily":
            return day + timedelta(days=count - 1)
        if rule == "weekly":       # through the Sunday of its last week, whatever its day
            return _monday(day) + timedelta(days=7 * count - 1)
        if rule == "monthly":
            return _last_of_month(day.year, day.month + count - 1)
        return date(day.year + count - 1, 12, 31)
    except (ValueError, OverflowError):     # after the year 9999, or no date
        return date.max


def retention(names: list[str], policy: Policy | None = None,
              today: date | None = None) -> dict[str, dict]:
    """How long each snapshot is kept, for the pages; the arguments are those of ``kept_by()``.

    Returns:
        Per name ``rules``, the rules that keep it, and ``until``, the last day one of them
        does as ``YYYY-MM-DD``; None when no rule keeps it, so the next retention removes it.
    """
    policy = policy or Policy()
    return {name: {"rules": rules,
                   "until": max(_kept_until(name, rule, getattr(policy, rule))
                                for rule in rules).isoformat() if rules else None}
            for name, rules in kept_by(names, policy, today).items()}


# ----------------------------------------------------------------------------
# A clock that is wrong
# ----------------------------------------------------------------------------

# With more than this between two snapshots, one of the dates may be of a wrong clock: no
# schedule leaves more than a year out
_LONGEST_GAP = timedelta(days=366)
_NEWEST = 7

# In the task's folder: the snapshots that the last retention left
KEPT_LIST = "kept.lst"


def remember(task_dir: Path) -> None:
    """Write down which snapshots a retention left, for ``last_left()``."""
    left = _dates([p.name for p in task_dir.iterdir()])
    new = task_dir / f"{KEPT_LIST}.new"
    new.write_text("".join(f"{name}\n" for name in left), encoding="utf-8")
    new.replace(task_dir / KEPT_LIST)


def last_left(task_dir: Path) -> set[str]:
    """The snapshots that the last retention left; empty when that is not known, as before the
    first one."""
    try:
        return set((task_dir / KEPT_LIST).read_text(encoding="utf-8").split())
    except (OSError, ValueError):
        return set()


def doubtful_dates(names: list[str], known: set[str] | None = None) -> str | None:
    """Why the retention must not trust the dates of the snapshots, or None.

    When the server's clock was far ahead during a backup, every older snapshot is outside the
    rules at once. Only the newest snapshots are looked at, so after a real pause of more than a
    year the retention goes on by itself.

    Args:
        names: The snapshots there are.
        known: Those the last retention left (``last_left()``). A gap between two of them was
            there then already, and is no reason: a policy with few snapshots makes such gaps,
            as between the first of two years.
    """
    known = known or set()
    for earlier, later in pairwise(_dates(names)[-_NEWEST:]):
        first, second = _day(earlier), _day(later)
        if first and second and second - first > _LONGEST_GAP and not {earlier, later} <= known:
            return (f"No old snapshots were removed: there is more than a year between those of "
                    f"{earlier} and {later}, so the server's clock may be wrong, or have been "
                    f"wrong. Check the clock, and remove the snapshot with the wrong date. When "
                    f"both dates are right, this ends by itself after a few more backups.")
    return None


if __name__ == "__main__":
    chosen = Policy(*(int(count) for count in sys.argv[1:]))
    for snapshot, keeping in sorted(kept_by(sys.stdin.read().splitlines(), chosen).items()):
        if keeping:
            print(snapshot)
