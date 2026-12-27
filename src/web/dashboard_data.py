"""Read-only queries against log.db for the dashboard.

All functions accept a db_path (Path) and return plain dicts/lists so
the routes stay thin and the data layer is independently testable.

Schema (from database.py):
    task_run (
        id_task, dt_task_start, dt_task_end, success_task,
        id_step, dt_step_start, dt_step_end, success_step,
        dir_from, dir_to, time_elapsed, skip_reason, interrupted,
        stopped
    )

A "run" is the set of rows that share the same (id_task, dt_task_start).
A run is considered successful when success_task = 1 (set by BackupTask
itself). This correctly captures failures where steps were skipped entirely
(e.g. remote host unreachable — sync never ran, so no failed step was recorded).
A run with ``interrupted = 1`` did not end: it was stopped by a restart, and
stored as failed when the server started again. One with ``stopped = 1`` was
stopped by a person: neither a success nor a failure.
"""

import sqlite3
import statistics
from pathlib import Path

from backup_server import language as engine
from backup_server.database import (
    INTERRUPTED_CHECK,
    INTERRUPTED_RESTORE,
    INTERRUPTED_STEP,
    NOT_REACHED_STEP,
    REMOTE,
)
from backup_server.pins import PINNED_TODAY
from backup_server.remote_restore import STOPPED_RESTORE
from backup_server.space import NO_SNAPSHOT
from backup_server.stop import NOT_RUN_STEP, PREVIOUS_FAILED, STOPPED_SPACE, STOPPED_STEP
from backup_server.trial_log import INTERRUPTED_TRIAL
from web.clock import show_unix
from web.i18n import _, language
from web.messages import tried_name

# The steps the task table shows how long they usually take
STEP_ESTIMATES = ("backup", "retention", "sync", "space")

# Why a step did not run because an earlier one failed. With another reason, such as a host that
# is off, the step itself is what went wrong
_AFTER_A_FAILURE = (PREVIOUS_FAILED, NO_SNAPSHOT)


def _connect(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite connection to the dashboard database with row dict access.

    This helper centralises connection creation so all queries share the same
    row factory configuration and can access columns by name.

    Args:
        db_path (Path): Filesystem path to the SQLite database file.

    Returns:
        sqlite3.Connection: An open connection configured with Row objects.
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _flag(conn: sqlite3.Connection, column: str) -> str:
    """The SQL for a run's 0 or 1 in *column* of task_run. A log.db from before
    the column gets it at the next backup (``LogDB`` migrates it); until then it
    reads as 0."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(task_run)")}
    return f"MAX(COALESCE({column}, 0))" if column in columns else "0"


def _ts(unix: float | None) -> str:
    """Convert a Unix timestamp into a display string in the server's time zone.

    This formats timestamps for use in the dashboard views and returns a
    placeholder when no timestamp is available.

    Args:
        unix (float | None): The Unix timestamp in seconds, or None if missing.

    Returns:
        str: ``YYYY-MM-DD HH:MM`` and the zone's abbreviation, such as ``CET``,
        or ``"—"`` when no value is provided.
    """
    if unix is None:
        return "—"
    return show_unix(unix)


def _runs(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every backup run, the oldest first: its task, its start, whether it succeeded, and
    whether it was stopped or interrupted."""
    return conn.execute(f"""
        SELECT
            id_task,
            dt_task_start,
            MIN(success_task) AS success_task,
            {_flag(conn, "stopped")} AS stopped,
            {_flag(conn, "interrupted")} AS interrupted
        FROM task_run
        GROUP BY id_task, dt_task_start
        ORDER BY dt_task_start
    """).fetchall()


def _count_from(conn: sqlite3.Connection) -> dict[str, float]:
    """From when the runs count, per task that has a moment of its own and for all tasks with
    ``""`` (``LogDB.count_runs_from``); a log.db from before it has none."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                        "AND name = 'count_from'").fetchone():
        return {}
    return dict(conn.execute("SELECT id_task, dt_from FROM count_from").fetchall())


def get_summary(db_path: Path, task_name: str | None = None) -> dict:
    """The number of backup runs, of all tasks or of one, for the top of the history.

    Runs that a person stopped are neither successful nor failed, and are left out of the
    success rate. Runs from before the moment someone chose to count from are left out of
    every number.

    Args:
        db_path (Path): Filesystem path to the SQLite dashboard database.
        task_name (str | None): The task to count; None for all.

    Returns:
        dict: ``total_runs``, ``successful_runs``, ``failed_runs``, ``stopped_runs`` and
        ``success_rate`` (None when no run is left to work it out from), ``tasks``, the
        name of every task that ever ran, and ``has_runs``, whether there is any to count.
        ``since`` is from when they count, for display, or None for every run; of all tasks,
        ``apart`` has those that count from another moment, each with its own ``since``.
    """
    rows, moments = [], {}
    if db_path.exists():
        with _connect(db_path) as conn:
            rows, moments = _runs(conn), _count_from(conn)
    tasks = sorted({r["id_task"] for r in rows})
    everyone = moments.get("", 0)
    shown = [r for r in rows if task_name in (None, r["id_task"])]
    counted = [r for r in shown
               if r["dt_task_start"] > moments.get(r["id_task"], everyone)]
    since = everyone if task_name is None else moments.get(task_name, everyone)
    apart = [] if task_name else [
        {"task": task, "since": _ts(moments[task]) if moments[task] else None}
        for task in tasks if moments.get(task, everyone) != everyone]
    successful = sum(bool(r["success_task"]) for r in counted)
    stopped = sum(bool(r["stopped"]) for r in counted)
    ended = len(counted) - stopped
    return {
        "total_runs": len(counted),
        "successful_runs": successful,
        "failed_runs": ended - successful,
        "stopped_runs": stopped,
        "success_rate": round(100 * successful / ended) if ended else None,
        "tasks": tasks,
        "has_runs": bool(shown),
        "since": _ts(since) if since else None,
        "apart": apart,
    }


def get_last_results(db_path: Path) -> dict[str, dict]:
    """How the last backup of each task went, for the dashboard. A restore, a check or a
    trial is not a backup.

    Returns:
        dict[str, dict]: Per task that ever ran ``last``, its last run, and ``counts``, the last
        one that nobody stopped, which tells how the task is doing; None when each was stopped.
        A run has ``result`` (``succeeded``, ``failed``, ``interrupted`` or ``stopped``) and
        ``started``, for display.
    """
    if not db_path.exists():
        return {}
    with _connect(db_path) as conn:
        rows = _runs(conn)
    results: dict[str, dict] = {}
    for r in rows:
        result = ("succeeded" if r["success_task"] else "stopped" if r["stopped"]
                  else "interrupted" if r["interrupted"] else "failed")
        run = {"result": result, "started": _ts(r["dt_task_start"])}
        task = results.setdefault(r["id_task"], {"last": None, "counts": None})
        task["last"] = run
        if result != "stopped":
            task["counts"] = run
    return results


def get_task_history(db_path: Path, task_name: str | None = None, limit: int = 50) -> list[dict]:
    """Return recent run history and step details for a given task.

    This fetches the most recent runs from the dashboard database, aggregating
    per-run success and timing information along with a breakdown of individual steps.

    Args:
        db_path (Path): Filesystem path to the SQLite dashboard database.
        task_name (str | None): Optional task identifier to filter runs; when None,
            all tasks are included.
        limit (int): Maximum number of runs to return, ordered from most recent first.

    Returns:
        list[dict]: A list of run dictionaries, each containing task metadata, timing,
        overall success, and a nested ``steps`` list describing each step in the run.
    """
    if not db_path.exists():
        return []

    run_rows, step_rows = _fetch_run_and_step_rows(db_path, task_name, limit)
    others = [run for read in (_restore_runs, _check_runs, _trial_runs)
              for run in read(db_path, task_name, limit)]
    if not run_rows:
        return sorted(others, key=lambda run: run["dt"], reverse=True)[:limit]

    steps_by_run = _index_steps_by_run(step_rows)

    runs: list[dict] = []
    for r in run_rows:
        key = (r["id_task"], r["dt_task_start"])
        # Use success_task (set by BackupTask itself) as the authoritative
        # outcome. Step-count comparison misses failures where steps were
        # skipped entirely (e.g. remote host unreachable — sync never ran).
        success = bool(r["success_task"])
        elapsed_secs = (r["dt_task_end"] or r["dt_task_start"]) - r["dt_task_start"]
        h, rem = divmod(int(elapsed_secs), 3600)
        m, s = divmod(rem, 60)
        # An interrupted run has no end
        elapsed = f"{h:02d}:{m:02d}:{s:02d}" if r["dt_task_end"] is not None else "—"
        runs.append(
            {
                "task": r["id_task"],
                "started": _ts(r["dt_task_start"]),
                "ended": _ts(r["dt_task_end"]),
                "elapsed": elapsed,
                "success": success,
                "interrupted": bool(r["interrupted"]),
                "stopped": bool(r["stopped"]),
                "steps": steps_by_run.get(key, []),
                "kind": "backup",
                "dt": r["dt_task_start"],
            }
        )
    if others:
        runs = sorted(runs + others, key=lambda run: run["dt"], reverse=True)[:limit]
    return runs


def _restore_runs(db_path: Path, task_name: str | None, limit: int) -> list[dict]:
    """The latest restores (``LogDB.start_restore``), in the form of the runs
    of ``get_task_history``, with the one step ``restore``; a restore that is
    going has no result yet."""
    runs = []
    for r in _latest(db_path, "restore_run", task_name, limit):
        going = r["success"] is None
        interrupted = r["message"] == INTERRUPTED_RESTORE
        stopped = r["message"] == STOPPED_RESTORE
        place = f"{r['snapshot']}/{r['path']}"
        # Not in a database that this version did not write to yet
        remote = "remote" in r.keys() and bool(r["remote"])  # noqa: SIM118 (a Row, no dict)
        elapsed = (format_duration_hms(r["dt_end"] - r["dt_start"])
                   if r["dt_end"] is not None else "—")
        step = {
            "step": "restore",
            "success": bool(r["success"]),
            "started": _ts(r["dt_start"]),
            "elapsed": elapsed,
            "dir_from": _("%(place)s on the remote store", place=place) if remote else place,
            "dir_to": r["dir_to"] or "—",
            # The message is the reason when it failed, and what it did when not
            "skip_reason": None if r["success"] else (r["message"] or None),
            "message": r["message"],
            "interrupted": interrupted,
            "stopped": stopped,
            "going": going,
        }
        runs.append({
            "task": r["id_task"],
            "started": _ts(r["dt_start"]),
            "ended": _ts(r["dt_end"]),
            "elapsed": elapsed,
            "success": bool(r["success"]),
            "interrupted": interrupted,
            "stopped": stopped,
            "going": going,
            "steps": [step],
            "kind": "restore",
            "remote": remote,
            "mode": r["mode"],
            "dt": r["dt_start"],
        })
    return runs


def _check_runs(db_path: Path, task_name: str | None, limit: int) -> list[dict]:
    """The latest checks of snapshots (``LogDB.start_check``), in the form of
    the runs of ``get_task_history``."""
    return [_one_step_run(row, "check", interrupted=INTERRUPTED_CHECK, dir_from=row["snapshot"],
                          dir_to=_("remote store") if row["against"] == REMOTE else _("source"))
            for row in _latest(db_path, "check_run", task_name, limit)]


def _trial_runs(db_path: Path, task_name: str | None, limit: int) -> list[dict]:
    """The latest trials of a restore (``LogDB.trials``), in the same form."""
    return [{**_one_step_run(row, "trial", interrupted=INTERRUPTED_TRIAL,
                             dir_from=_("remote store"), dir_to=_("this server")),
             "task": tried_name(row["id_task"])}
            for row in _latest(db_path, "trial_run", task_name, limit)]


def _latest(db_path: Path, table: str, task_name: str | None, limit: int) -> list[sqlite3.Row]:
    """The latest rows of a table with a run each; none when this version did not write to the
    database yet, and the table is not there."""
    where = "WHERE id_task = ?" if task_name else ""
    params: tuple[object, ...] = (task_name,) if task_name else ()
    with _connect(db_path) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                            (table,)).fetchone():
            return []
        return conn.execute(
            f"SELECT * FROM {table} {where} ORDER BY dt_start DESC, id DESC LIMIT ?",
            (*params, limit)).fetchall()


def _one_step_run(row: sqlite3.Row, kind: str, interrupted: str, dir_from: str,
                  dir_to: str) -> dict:
    """A check or a trial as a run with one step of that name; one that is going has no result
    yet.

    Args:
        interrupted: The message of one that a restart interrupted.
    """
    success = bool(row["success"])
    result = {
        "success": success,
        "started": _ts(row["dt_start"]),
        "elapsed": format_duration_hms(row["dt_end"] - row["dt_start"]) if row["dt_end"] else "—",
        "interrupted": row["message"] == interrupted,
        "going": row["dt_end"] is None and row["success"] is None,
    }
    step = {
        **result, "step": kind, "dir_from": dir_from, "dir_to": dir_to, "id": row["id"],
        "skip_reason": None if success else (row["message"] or None), "message": row["message"],
    }
    return {
        **result, "task": row["id_task"], "ended": _ts(row["dt_end"]), "steps": [step],
        "kind": kind, "monthly": bool(row["monthly"]), "dt": row["dt_start"],
    }


def format_duration_hms(seconds: float) -> str:
    """*seconds* as ``HH:MM:SS``, as the history shows how long a run took."""
    h, rem = divmod(int(max(0, seconds)), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _fetch_run_and_step_rows(
    db_path: Path, task_name: str | None, limit: int
) -> tuple[list[sqlite3.Row], list[sqlite3.Row]]:
    """Fetch aggregated run rows and per-step rows for the requested history query.

    This applies the optional task filter and row limit, returning both per-run
    summary rows and the underlying step rows used to build the task history.

    Args:
        db_path (Path): Filesystem path to the SQLite dashboard database.
        task_name (str | None): Optional task identifier to filter runs; when None,
            all tasks are included.
        limit (int): Maximum number of runs to fetch when aggregating history.

    Returns:
        tuple[list[sqlite3.Row], list[sqlite3.Row]]: A pair of row lists containing
        the aggregated run rows and their corresponding step rows.
    """
    where = "WHERE id_task = ?" if task_name else ""
    params: tuple[object, ...] = (task_name,) if task_name else ()

    with _connect(db_path) as conn:
        # As in _flag: an older log.db may not have the column yet
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(task_run)")}
        run_rows = conn.execute(
            f"""
            SELECT
                id_task,
                dt_task_start,
                MAX(dt_task_end)    AS dt_task_end,
                COUNT(*)            AS step_count,
                SUM(success_step)   AS ok_steps,
                MIN(success_task)   AS success_task,
                {_flag(conn, "interrupted")} AS interrupted,
                {_flag(conn, "stopped")} AS stopped
            FROM task_run
            {where}
            GROUP BY id_task, dt_task_start
            ORDER BY dt_task_start DESC
            LIMIT ?
        """,
            (*params, limit),
        ).fetchall()

        if not run_rows:
            return [], []

        placeholders = ",".join("?" * len(run_rows))
        starts = [r["dt_task_start"] for r in run_rows]
        skip_reason = "skip_reason" if "skip_reason" in columns else "NULL AS skip_reason"
        step_rows = conn.execute(
            f"""
            SELECT id_task, dt_task_start, id_step,
                    dt_step_start, dt_step_end,
                    success_step, dir_from, dir_to, time_elapsed,
                    {skip_reason}
            FROM task_run
            WHERE dt_task_start IN ({placeholders})
            ORDER BY dt_task_start DESC, dt_step_start ASC
        """,
            starts,
        ).fetchall()

    return list(run_rows), list(step_rows)


def _index_steps_by_run(step_rows: list[sqlite3.Row]) -> dict[tuple[object, object], list[dict]]:
    """Group step rows by (task, run start) key for quick lookup when building runs.

    This prepares a mapping from each run to its ordered list of step dictionaries,
    ready to be embedded in the final task history response.

    Args:
        step_rows (list[sqlite3.Row]): The raw step rows fetched from the database.

    Returns:
        dict[tuple[object, object], list[dict]]: A mapping from ``(id_task, dt_task_start)``
        to an ordered list of step detail dictionaries.
    """
    steps_by_run: dict[tuple[object, object], list[dict]] = {}
    for s in step_rows:
        row = dict(s)
        key = (row["id_task"], row["dt_task_start"])
        steps_by_run.setdefault(key, []).append(
            {
                "step": row["id_step"],
                "success": bool(row["success_step"]),
                "started": _ts(row["dt_step_start"]),
                "elapsed": row["time_elapsed"] or "—",
                "dir_from": row["dir_from"] or "—",
                "dir_to": row["dir_to"] or "—",
                "skip_reason": row["skip_reason"] or None,
                # A step that did not run has no duration
                "skipped": row["dt_step_end"] in (None, row["dt_step_start"]),
                "interrupted": row["skip_reason"] == INTERRUPTED_STEP,
                "stopped": row["skip_reason"] in (STOPPED_STEP, STOPPED_SPACE),
                "pinned": row["skip_reason"] == PINNED_TODAY,
                "not_run": row["skip_reason"] == NOT_RUN_STEP,
                "not_reached": row["skip_reason"] == NOT_REACHED_STEP,
                "after_failure": row["skip_reason"] in _AFTER_A_FAILURE,
            }
        )
    return steps_by_run


def get_step_estimates(db_path: Path, step: str = "backup", runs: int = 5) -> dict[str, float]:
    """Return how long *step* usually takes, per task, for the progress bars.

    The estimate is the median duration of the step in the task's last *runs*
    successful runs of that step; one that took no time did not run. A median is
    not thrown off by one unusually slow run, such as the first backup of a task.

    Args:
        db_path (Path): Filesystem path to the SQLite dashboard database.
        step (str): The step to estimate.
        runs (int): How many recent runs to take into account.

    Returns:
        dict[str, float]: Seconds per task name; tasks without a successful
        run of the step are left out.
    """
    if not db_path.exists():
        return {}
    try:
        with _connect(db_path) as conn:
            return _step_estimates(conn, step, runs)
    except sqlite3.Error:
        return {}


def _step_estimates(conn: sqlite3.Connection, step: str, runs: int) -> dict[str, float]:
    """Body of ``get_step_estimates``, on an open connection."""
    # Only the last *runs* rows per task leave the database; the index
    # LogDB creates on (id_step, success_step, id_task, dt_step_start)
    # serves the filter and the order.
    rows = conn.execute(
        """
        SELECT id_task, secs FROM (
            SELECT id_task,
                   dt_step_end - dt_step_start AS secs,
                   ROW_NUMBER() OVER (
                       PARTITION BY id_task ORDER BY dt_step_start DESC
                   ) AS recent
            FROM task_run
            WHERE id_step = ? AND success_step = 1
              AND dt_step_start IS NOT NULL AND dt_step_end > dt_step_start
        )
        WHERE recent <= ?
        """,
        (step, runs),
    ).fetchall()
    durations: dict[str, list[float]] = {}
    for row in rows:
        durations.setdefault(row["id_task"], []).append(row["secs"])
    return {task: statistics.median(secs) for task, secs in durations.items()}


def get_task_durations(db_path: Path, runs: int = 5) -> dict[str, dict]:
    """Return how long each task's runs usually take, for the dashboard.

    The run as a whole is the median over the task's last *runs* successful
    runs; each step is the median of its last *runs* successful runs, as in
    ``get_step_estimates``. Both are read in one transaction.

    Args:
        db_path (Path): Filesystem path to the SQLite dashboard database.
        runs (int): How many recent runs to take into account.

    Returns:
        dict[str, dict]: Per task name ``{"total": seconds, "steps": {step:
        seconds}}``; tasks without a successful run are left out.
    """
    if not db_path.exists():
        return {}
    try:
        with _connect(db_path) as conn:
            # One read transaction for the totals and the steps, so a run
            # stored meanwhile cannot make them disagree
            conn.execute("BEGIN")
            # One row per run: the rows of a run share id_task and dt_task_start
            rows = conn.execute(
                """
                SELECT id_task, secs FROM (
                    SELECT id_task,
                           MAX(dt_task_end) - dt_task_start AS secs,
                           ROW_NUMBER() OVER (
                               PARTITION BY id_task ORDER BY dt_task_start DESC
                           ) AS recent
                    FROM task_run
                    WHERE success_task = 1 AND dt_task_start IS NOT NULL
                    GROUP BY id_task, dt_task_start
                    HAVING MAX(dt_task_end) >= dt_task_start
                )
                WHERE recent <= ?
                """,
                (runs,),
            ).fetchall()
            steps = {
                step: _step_estimates(conn, step, runs) for step in STEP_ESTIMATES
            }
            conn.rollback()  # only read
    except sqlite3.Error:
        return {}

    totals: dict[str, list[float]] = {}
    for row in rows:
        totals.setdefault(row["id_task"], []).append(row["secs"])
    return {
        task: {
            "total": statistics.median(secs),
            "steps": {step: est[task] for step, est in steps.items() if task in est},
        }
        for task, secs in totals.items()
    }


def format_duration(seconds: float | None) -> str:
    """A duration for display: ``45 s``, ``12 min``, ``1 h 5 min``; ``—`` for none."""
    if seconds is None:
        return "—"
    secs = max(0, round(seconds))
    if secs < 60:
        return _("%(secs)s s", secs=secs)
    mins = round(secs / 60)
    if mins < 60:
        return _("%(mins)s min", mins=mins)
    return _("%(hours)s h %(mins)s min", hours=mins // 60, mins=mins % 60)


def format_bytes(size: int | None) -> str:
    """A size for display in the language of the page: ``340 MB``, ``1.2 GB``; ``—`` for none."""
    return engine.size(size, language())
