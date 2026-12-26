"""*More settings*, the folded part of the task form and of the General page.

It holds what is rarely set. While it is closed it names each value in it that is not the
standard one, and it opens by itself when something in it is wrong. The fields are saved the
same, open or closed.
"""

from collections.abc import Callable, Mapping

from backup_server.config_file import DEFAULT_STORE_WARNING_DAYS, bandwidth_limit_bytes
from web.i18n import _, ngettext

# The fields that are in it, by the names they have in the forms
TASK_FIELDS = ("sync_bandwidth_limit", "stale_after_days")
GENERAL_FIELDS = ("store_warning_days", "sync_bandwidth_limit", "monthly_check")


def _text(values: Mapping, field: str) -> str:
    return (values.get(field) or "").strip()


def _together(texts: list[str]) -> str:
    return " · ".join(texts) or _("Everything as standard")


def of_task(values: Mapping) -> str:
    """What the closed part of the task form says, for the form's *values*. A limit of 0 is
    named too: such a task does not follow the limit for all tasks."""
    texts = []
    if limit := _text(values, "sync_bandwidth_limit"):
        texts.append(_("No speed limit") if bandwidth_limit_bytes(limit) == 0
                     else _("Speed limit %(limit)s", limit=limit))
    if days := _text(values, "stale_after_days"):
        texts.append(ngettext("Late after %(num)s day", "Late after %(num)s days", int(days))
                     if days.isdecimal() else f"{_('Late after, in days')}: {days}")
    return _together(texts)


def of_settings(values: Mapping) -> str:
    """What the closed part of the General page says, for the form's *values*."""
    texts = []
    days = _text(values, "store_warning_days")
    if days and days != str(DEFAULT_STORE_WARNING_DAYS):
        texts.append(ngettext("Warns %(num)s day before the store is full",
                              "Warns %(num)s days before the store is full", int(days))
                     if days.isdecimal()
                     else f"{_('Warn before the local store is full, in days')}: {days}")
    limit = _text(values, "sync_bandwidth_limit")
    if limit and bandwidth_limit_bytes(limit) != 0:
        texts.append(_("Speed limit %(limit)s", limit=limit))
    if not _text(values, "monthly_check"):
        texts.append(_("No monthly check"))
    return _together(texts)


def is_wrong(fields: tuple[str, ...], form: Mapping, errors: list[str],
             written: Callable[[Mapping], tuple[str | None, list[str]]]) -> bool:
    """Whether one of *errors*, what *written* says is wrong with *form*, is about one of
    *fields*: without them it is not there."""
    if not errors:
        return False
    without = {name: value for name, value in form.items() if name not in fields}
    return any(error not in written(without)[1] for error in errors)
