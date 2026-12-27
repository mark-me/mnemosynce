"""The chart on a task's Snapshots page: per snapshot what it added, in the
colour of the retention rule that keeps it, and the total per rule.

``chart()`` turns the figures that were counted after the last backup
(``LogDB.snapshot_space``) into the widths and texts the template draws; it
reads no snapshot.
"""

from collections.abc import Collection

from backup_server.retention import RULES
from web.dashboard_data import format_bytes
from web.i18n import _, day

PINNED = "pinned"
NO_RULE = "none"

# In the oldest snapshot everything is new. Its bar is cut off when it is more
# than CUT_FROM times as long as the next one, which then gets CUT_WIDTH
# percent of the width.
CUT_FROM = 3
CUT_WIDTH = 75


def labels() -> dict[str, str]:
    """What each rule is called."""
    return {"daily": _("Daily"), "weekly": _("Weekly"), "monthly": _("Monthly"),
            "yearly": _("Yearly"), PINNED: _("Pinned"), NO_RULE: _("Goes at the next backup")}


def _rule(kept: dict | None, pinned: bool) -> str:
    """What keeps a snapshot longest, so it counts for one only: a pin, else its heaviest
    rule."""
    if pinned:
        return PINNED
    names = kept["rules"] if kept else []
    return max(names, key=RULES.index) if names else NO_RULE


def _details(name: str, space: dict, kept: dict | None, pinned: bool) -> str:
    """A bar's figures in words, one per line, for its tooltip."""
    until = kept["until"] if kept else None
    return "\n".join([
        _("%(name)s: %(size)s added", name=name, size=format_bytes(space["added"])),
        _("As a full copy: %(size)s", size=format_bytes(space["full_copy"])),
        _("Freed when deleted: %(size)s", size=format_bytes(space["freed"])),
        _("Pinned: kept until you unpin it") if pinned else
        _("Kept until %(day)s", day=day(until)) if until else labels()[NO_RULE],
    ])


def chart(names: list[str], spaces: dict[str, dict], kept: dict[str, dict],
          pinned: Collection[str] = ()) -> dict | None:
    """The chart of a task's snapshots.

    Args:
        names: The snapshots there are, newest first.
        spaces: Per snapshot its figures as last counted, ``added``,
            ``full_copy`` and ``freed``; none for one not counted yet.
        kept: Per snapshot how long it is kept, from ``retention.retention()``.
        pinned: The snapshots that are pinned.

    Returns:
        ``bars``, one per snapshot in the order of *names*: ``name``, ``rule``,
        ``label``, ``added`` (as text, "" when not counted), ``width`` (in
        percent), ``cut`` and ``details``; ``totals``, per rule that keeps a
        counted snapshot ``rule``, ``label`` and ``added``; and ``cut``,
        whether the oldest bar is cut off. None when nothing was counted.
    """
    added = {n: spaces[n]["added"] for n in names
             if n in spaces and spaces[n]["added"] is not None}
    if not added:
        return None
    oldest = min(names)
    longest = max(added.values())
    others = max((size for n, size in added.items() if n != oldest), default=0)
    cut = others > 0 and added.get(oldest, 0) > CUT_FROM * others

    def width(name: str) -> float:
        if cut:
            return 100 if name == oldest else round(CUT_WIDTH * added[name] / others, 2)
        return round(100 * added[name] / longest, 2) if longest else 0

    called = labels()
    bars, sums = [], {}
    for name in names:
        rule = _rule(kept.get(name), name in pinned)
        counted = name in added
        bars.append({
            "name": name, "rule": rule, "label": called[rule],
            "added": format_bytes(added[name]) if counted else "",
            "width": width(name) if counted else 0,
            "cut": cut and name == oldest,
            "details": _details(name, spaces[name], kept.get(name), name in pinned)
            if counted else "",
        })
        if counted:
            sums[rule] = sums.get(rule, 0) + added[name]
    totals = [{"rule": rule, "label": called[rule], "added": format_bytes(sums[rule])}
              for rule in (*RULES, PINNED, NO_RULE) if rule in sums]
    return {"bars": bars, "totals": totals, "cut": cut}
