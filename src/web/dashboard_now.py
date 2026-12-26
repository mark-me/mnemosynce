"""The line at the top of the dashboard: whether the backups are in order now.

All is well when the last backup of every task succeeded, and no warning is open about a task,
a source or a store. A run that a person stopped does not count, and a task without a backup yet
is no fault: its first one is still to come. Runs from before say nothing here; the history
counts those.
"""

from datetime import datetime, timedelta

from web.clock import server_zone, show, show_time
from web.i18n import _, ngettext


def now_line(tasks: list[str], results: dict[str, dict], warned: set[str], stores: set[str],
             planned: list[tuple[datetime, str]]) -> dict | None:
    """What the line says.

    Args:
        tasks: The tasks in the configuration, in its order.
        results: How the last backup of each went (``dashboard_data.get_last_results``).
        warned: The tasks a warning is open about.
        stores: The stores a warning is open about: ``local``, ``remote``.
        planned: The next run of each task that has one, with its name.

    Returns:
        ``tone`` (``good``, ``wrong`` or ``new`` while a first backup is still to come), ``text``
        and ``next``, when the next backup is; None without tasks.
    """
    if not tasks:
        return None
    counts = {task: (results.get(task) or {}).get("counts") for task in tasks}
    wrong = [task for task in tasks
             if task in warned or (counts[task] and counts[task]["result"] != "succeeded")]
    new = [task for task in tasks if not counts[task] and task not in wrong]
    good = len(tasks) - len(wrong) - len(new)

    texts = []
    if wrong:
        texts.append(ngettext("%(num)s task needs a look: %(tasks)s.",
                              "%(num)s tasks need a look: %(tasks)s.",
                              len(wrong), tasks=", ".join(wrong)))
    if stores:
        texts.append(_stores_text(stores))
    if not texts and good:
        texts.append(ngettext("%(num)s task has a good backup.",
                              "%(num)s tasks have a good backup.", good) if new or good < 3
                     else _("All %(num)s tasks have a good backup.", num=good))
    if new:
        texts.append(_("The first backup is still to come: %(tasks)s.", tasks=", ".join(new)))
    return {
        "tone": "wrong" if wrong or stores else "new" if new else "good",
        "text": " ".join(texts),
        "next": _next_text(planned),
    }


def _stores_text(stores: set[str]) -> str:
    if len(stores) > 1:
        return _("The local and the remote store need a look.")
    return _("The local store needs a look.") if "local" in stores \
        else _("The remote store needs a look.")


def _next_text(planned: list[tuple[datetime, str]]) -> str:
    """When the next backup is, and of which tasks."""
    if not planned:
        return _("No backup is planned.")
    moment = min(when for when, _task in planned)
    tasks = ", ".join(task for when, task in planned if when == moment)
    return _("Next: %(when)s (%(tasks)s).", when=_when(moment), tasks=tasks)


def _when(moment: datetime) -> str:
    """Today and tomorrow in words, and another day by its date."""
    today = datetime.now(server_zone()).date()
    day = moment.astimezone(server_zone()).date()
    time = show_time(moment, seconds=False)
    if day == today:
        return _("today at %(time)s", time=time)
    if day == today + timedelta(days=1):
        return _("tomorrow at %(time)s", time=time)
    return show(moment, weekday=True)
