"""The checks of snapshots (``backup_server.check``): which the monthly check does, and what is
told of a check that found a fault, whoever started it.

A check that finds a fault, or a monthly check that could not be done, is told at once, by email
and with a notification (``web.tell``); every check that ended is in the next report of a run, or
in the weekly summary. ``web.runs`` runs them.
"""

from pathlib import Path

from backup_server.check import REMOTE, Check, synced
from backup_server.check_report import compose, needs_email, notice
from web.config_file import read_config
from web.snapshot_stores import ssh_config, with_snapshots
from web.tell import tell


def monthly_checks(app, config: dict | None = None) -> list[Check]:
    """The checks of the monthly check: per task with snapshots, the newest
    that is on the remote store, or else the newest, which the check then
    says was not sent yet."""
    config = read_config(app) if config is None else config
    store, remote = config.get("dir_backup_local"), config.get("dir_backup_remote")
    if not isinstance(store, str) or not isinstance(remote, str):
        return []
    checks = []
    for task, found in with_snapshots(config, store):
        task_dir = Path(store) / task["name"]
        sent = synced(task_dir, remote, task["name"])
        checks.append(Check(
            task=task["name"], snapshot=next((s for s in found if s in sent), found[0]),
            against=REMOTE, task_dir=task_dir, dir_source=task["dir_source"], dir_remote=remote,
            ssh_config_file=ssh_config(app), monthly=True,
        ))
    return checks


def tell_checks(app, statuses: list[dict]) -> bool:
    """Tell about the checks of *statuses* that need it (``needs_email``) at once.

    Returns:
        True when an email or notification was sent.
    """
    urgent = [s for s in statuses if needs_email(s)]
    if not urgent:
        return False
    config = read_config(app)
    return tell(app, config, "snapshot check",
                lambda sender, recipients: compose(urgent, sender, recipients),
                lambda: notice(urgent))
