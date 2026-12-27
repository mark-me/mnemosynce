"""The trials of a restore (``backup_server.trial`` and ``settings_trial``): what is tried of the
configuration, what is told of it, and what the dashboard says of the last ones.

Each task is tried by itself, and the copy of the settings after them, when one was sent. A trial
that failed is told as a check that found a fault is. ``web.runs`` runs them, and
``web.monthly_check`` has it do so each month.
"""

from pathlib import Path

from backup_server import settings_copy
from backup_server.check_report import needs_email
from backup_server.dumps import sqlite_copies
from backup_server.settings_trial import SettingsTrial
from backup_server.trial import Trial
from backup_server.trial_log import TrialLog
from backup_server.trial_report import compose, notice
from backup_server.trial_run import TrialRun
from web import snapshot_browser as browser
from web.clock import show_unix
from web.config_file import read_config, tasks_of
from web.messages import tried_name
from web.tell import tell


def trials(app, config: dict, task: str | None = None, monthly: bool = False) -> list[TrialRun]:
    """What is tried: each task with a snapshot, or only *task*, and the copy of the settings.

    Args:
        monthly: Whether it is the monthly trial, rather than one a person asked for.
    """
    store, remote = config.get("dir_backup_local"), config.get("dir_backup_remote")
    if not isinstance(store, str) or not store or not isinstance(remote, str) or not remote:
        return []
    ssh_config = Path(app.config["SSH_CONFIG_PATH"])
    ssh = ssh_config if ssh_config.is_file() else None
    data = Path(app.config["DB_PATH"]).parent
    found: list[TrialRun] = [
        Trial(one["name"], Path(store), remote, data, ssh, monthly, sqlite_copies(one))
        for one in tasks_of(config)
        if isinstance(one.get("name"), str) and isinstance(one.get("dir_source"), str)
        and task in (None, one["name"]) and browser.snapshots(Path(store) / one["name"])]
    kept = settings_copy.load(data)
    if kept and kept.made is not None:
        found.append(SettingsTrial(data, remote, ssh, monthly))
    return found


def tell_trials(app, statuses: list[dict]) -> bool:
    """Tell at once about the trials of *statuses* that failed, and about a monthly one that could
    not be done. Returns whether an email or a notification was sent."""
    urgent = [status for status in statuses if needs_email(status)]
    if not urgent:
        return False
    return tell(app, read_config(app), "trial of a restore",
                lambda sender, recipients: compose(urgent, sender, recipients),
                lambda: notice(urgent))


def last_ones(log: TrialLog, tasks: list[str]) -> dict | None:
    """What the last trials of *tasks* and of the settings say together, for the dashboard.

    Returns:
        ``failed``, the trials that did not go well, and ``dt``, when a restore was last tried;
        None when nothing was tried yet, or there was nothing to try.
    """
    latest = [trial for name, trial in log.latest().items()
              if name in ("", *tasks) and not trial["nothing"]]
    if not latest:
        return None
    return {"dt": max(trial["dt_start"] for trial in latest),
            "failed": [{**trial, "name": tried_name(trial["task"])}
                       for trial in latest if not trial["success"]]}


def shown(trial: dict) -> dict:
    """A trial from the history as its page shows it: with the ``name`` of what was tried, when it
    ``started``, whether it is ``going``, and ``files_tried``, the files with what became of each,
    the ones that failed first. The files of a trial that did not complete were not compared, so
    they are left out."""
    wrong = {one["path"]: one["kind"] for one in trial.get("differences") or []}
    paths = trial.get("paths") or [] if trial["completed"] else []
    files = [{"path": path, "state": wrong.get(path, "same")}
             for path in sorted(paths, key=lambda path: (path not in wrong, path))]
    return {**trial, "name": tried_name(trial["task"]), "started": show_unix(trial["dt_start"]),
            "files_tried": files, "going": trial["dt_end"] is None and not trial["interrupted"]}
