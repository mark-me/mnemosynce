import json
import logging
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from .large_files import ChangingFile
from .space import SPACE_STEP
from .trial_log import TrialLog

LOCAL = "local"
REMOTE = "remote"
# Per store, its tables of the space: the countings, and the snapshots as last counted
_SPACE_TABLES = {
    LOCAL: ("space_count", "snapshot_space"),
    REMOTE: ("remote_space_count", "remote_snapshot_space"),
}

logger = logging.getLogger(__name__)

STEPS = ("backup", "retention", "sync")

# Columns added after the first release, with their type: _migrate adds them
# to an older database.
_ADDED_COLUMNS = (("task_run", "skip_reason", "TEXT"), ("task_run", "interrupted", "INTEGER"),
                  ("task_run", "stopped", "INTEGER"), ("restore_run", "remote", "INTEGER"))

_COLUMNS = (
    "id_task, dt_task_start, dt_task_end, success_task, id_step, dt_step_start, "
    "dt_step_end, success_step, dir_from, dir_to, time_elapsed, skip_reason, interrupted, "
    "stopped"
)

# Why a step of an interrupted run has no result
INTERRUPTED_STEP = "Interrupted: Mnemosynce stopped during this step"
NOT_REACHED_STEP = "Not run: the run was interrupted"
INTERRUPTED_RESTORE = "Interrupted: Mnemosynce stopped during the restore"
INTERRUPTED_CHECK = "Interrupted: Mnemosynce stopped during the check"


class LogDB:
    """Storing all back-up run results to enable more prescriptive emails to the users"""

    def __init__(self, file_db: str):
        """Initializes a log database

        Args:
            file_db (str): The file that represents the database
        """
        self._file_db = file_db
        Path(file_db).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(file_db)
        self.trials = TrialLog(self.db)
        self._create_tables()
        self._migrate()

    def close(self) -> None:
        """Close the database connection. Call when done to avoid resource warnings."""
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def _create_tables(self) -> None:
        """Creates tables in the database if they don't exist"""
        cursor = self.db.cursor()
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS task_run
            (   id_task         TEXT,
                dt_task_start   REAL,
                dt_task_end     REAL,
                success_task    INTEGER,
                id_step         TEXT,
                dt_step_start   REAL,
                dt_step_end     REAL,
                success_step    INTEGER,
                dir_from        TEXT,
                dir_to          TEXT,
                time_elapsed    TEXT,
                skip_reason     TEXT
                )"""
        )
        # For the progress view's estimate: recent successful runs of a step
        cursor.execute(
            """CREATE INDEX IF NOT EXISTS idx_task_run_step_duration
            ON task_run (id_step, success_step, id_task, dt_step_start)"""
        )
        # A run that started and has not ended: the step it is on and the steps
        # it finished, as JSON. A row left here when the server starts belongs to
        # a run that was interrupted.
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS run_open
            (   id_task         TEXT,
                dt_task_start   REAL,
                id_step         TEXT,
                dt_step_start   REAL,
                steps           TEXT,
                lock_path       TEXT,
                PRIMARY KEY (id_task, dt_task_start)
            )"""
        )
        # Runs that did not happen as they should: kind 'interrupted' (dt is when
        # the run started, detail the step it was on) or 'missed' (dt is when the
        # schedule should have started it, detail why it did not). The next report
        # mentions each once; the dashboard warns of a missed run until the task
        # ran again or the warning is dismissed.
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS notice
            (   id              INTEGER PRIMARY KEY AUTOINCREMENT,
                kind            TEXT,
                id_task         TEXT,
                dt              REAL,
                detail          TEXT,
                dt_reported     REAL,
                dt_dismissed    REAL
            )"""
        )
        # The warning when backups stopped (see web.stale): per task when it
        # started watching it, when the task went late, and when it emailed
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS stale
            (   id_task         TEXT PRIMARY KEY,
                dt_first_seen   REAL,
                dt_late         REAL,
                dt_emailed      REAL
            )"""
        )
        # Where the space goes (see space.py): per counting after a run, what the
        # task's folder takes and the file system it is on, kept as history; and
        # per snapshot of the task, as last counted
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS space_count
            (   id_task         TEXT,
                dt_counted      REAL,
                used            INTEGER,
                full_copies     INTEGER,
                snapshots       INTEGER,
                store_size      INTEGER,
                store_free      INTEGER,
                PRIMARY KEY (id_task, dt_counted)
            )"""
        )
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS snapshot_space
            (   id_task         TEXT,
                snapshot        TEXT,
                added           INTEGER,
                freed           INTEGER,
                full_copy       INTEGER,
                dt_counted      REAL,
                PRIMARY KEY (id_task, snapshot)
            )"""
        )
        # The large files that keep changing (see large_files.py), found in that
        # count of the local store
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS changing_file
            (   id_task         TEXT,
                path            TEXT,
                size            INTEGER,
                changed         INTEGER,
                compared        INTEGER,
                copies          INTEGER,
                PRIMARY KEY (id_task, path)
            )"""
        )
        # The space again for the remote store, as far as it could be counted over
        # SSH: a figure it could not count is NULL, with the reasons in errors
        # (a JSON list of sentences)
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS remote_space_count
            (   id_task         TEXT,
                dt_counted      REAL,
                used            INTEGER,
                full_copies     INTEGER,
                snapshots       INTEGER,
                store_size      INTEGER,
                store_free      INTEGER,
                errors          TEXT,
                PRIMARY KEY (id_task, dt_counted)
            )"""
        )
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS remote_snapshot_space
            (   id_task         TEXT,
                snapshot        TEXT,
                added           INTEGER,
                freed           INTEGER,
                full_copy       INTEGER,
                dt_counted      REAL,
                PRIMARY KEY (id_task, snapshot)
            )"""
        )
        # The warning that a store is filling up (see web.store), per store
        # ('local' or 'remote'): when it began and when it was last emailed
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS store_warning_state
            (   store           TEXT PRIMARY KEY,
                dt_warned       REAL,
                dt_emailed      REAL
            )"""
        )
        # The stores by their path in the configuration (see store_marker.py):
        # marked when the file that tells them apart was left there, dt_missing
        # since when a store is refused because that file is gone, accepted
        # when the owner said that it is meant to be so
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS store_marker
            (   store           TEXT PRIMARY KEY,
                marked          INTEGER,
                accepted        INTEGER,
                dt_missing      REAL
            )"""
        )
        # The tasks whose source had no files while the newest snapshot has them
        # (see backup_task.py): dt_empty since when no backup is made of it,
        # accepted when the owner said that it is meant to be so
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS empty_source
            (   id_task         TEXT PRIMARY KEY,
                source          TEXT,
                accepted        INTEGER,
                dt_empty        REAL
            )"""
        )
        # From when the history counts the runs (see web.dashboard_data.get_summary):
        # per task that has a moment of its own, and for all tasks with '' as the task;
        # 0 counts every run
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS count_from
            (   id_task         TEXT PRIMARY KEY,
                dt_from         REAL
            )"""
        )
        # Restores of a file or folder to the source (see backup_server.restore),
        # apart from the backup runs, whose results tell whether a task is backed
        # up. A row without dt_end is a restore that is going, or was interrupted.
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS restore_run
            (   id              INTEGER PRIMARY KEY AUTOINCREMENT,
                id_task         TEXT,
                dt_start        REAL,
                dt_end          REAL,
                success         INTEGER,
                snapshot        TEXT,
                path            TEXT,
                dir_to          TEXT,
                mode            TEXT,
                files           INTEGER,
                bytes           INTEGER,
                message         TEXT,
                remote          INTEGER
            )"""
        )
        # Checks of a snapshot against the remote store or the source (see
        # backup_server.check), apart from the backup runs. A row without
        # dt_end is a check that is going, or was interrupted. differences is
        # JSON: [{"path", "kind"}], faults first; dt_reported is when a report
        # or summary mentioned it.
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS check_run
            (   id              INTEGER PRIMARY KEY AUTOINCREMENT,
                id_task         TEXT,
                dt_start        REAL,
                dt_end          REAL,
                success         INTEGER,
                completed       INTEGER,
                stopped         INTEGER,
                snapshot        TEXT,
                against         TEXT,
                monthly         INTEGER,
                files           INTEGER,
                bytes           INTEGER,
                faults          INTEGER,
                changed         INTEGER,
                differences     TEXT,
                more            INTEGER,
                message         TEXT,
                dt_reported     REAL
            )"""
        )
        self.trials.create()
        # When the last weekly summary was sent (see web.weekly_summary): one row
        cursor.execute(
            """CREATE TABLE IF NOT EXISTS summary
            (   id              INTEGER PRIMARY KEY CHECK (id = 1),
                dt_sent         REAL
            )"""
        )
        self.db.commit()

    def _migrate(self) -> None:
        """Add columns introduced after initial release without dropping existing data.

        Several connections may open the same old database at once (backups of
        different tasks, or the CLI next to the web app). The check and the
        ALTER TABLE run in one write transaction: BEGIN IMMEDIATE takes SQLite's
        write lock, so a second caller waits, then finds the column present.
        """
        if all(self._has_column(table, column) for table, column, _kind in _ADDED_COLUMNS):
            return
        self.db.commit()  # BEGIN fails inside an open transaction
        cursor = self.db.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        try:
            for table, column, kind in _ADDED_COLUMNS:
                if not self._has_column(table, column):
                    cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _has_column(self, table: str, column: str) -> bool:
        """Return True when *table* has *column*."""
        rows = self.db.execute(f"PRAGMA table_info({table})")
        return any(row[1] == column for row in rows)

    def add_task_run(self, task_status: dict, interrupted: bool = False) -> None:
        """Store task run results, and forget the run as an open run.

        Args:
            task_status (dict): Contains all information for a task run and its steps
            interrupted (bool): The run did not end: it was interrupted.
        """
        logger.info(
            f"Storing run information of '{task_status['name']}' to '{self._file_db}'"
        )
        with self.db:
            self._insert_run(task_status, interrupted)
            if task_status.get("space"):
                self._insert_space(task_status["name"], task_status["space"])
            if task_status.get("space_remote"):
                self._insert_space(task_status["name"], task_status["space_remote"], REMOTE)
            self.db.execute(
                "DELETE FROM run_open WHERE id_task = ? AND dt_task_start = ?",
                (task_status["name"], task_status["dt_task_start"]),
            )

    def _insert_space(self, task: str, space: dict, store: str = LOCAL) -> None:
        """Store a counting of the space (``space.TaskSpace.as_dict()``, or
        ``space.parse_remote()`` for the remote store): a row of history, and
        the task's snapshots as now; the caller commits."""
        count, snapshots = _SPACE_TABLES[store]
        columns = "id_task, dt_counted, used, full_copies, snapshots, store_size, store_free"
        values = [task, space["dt_counted"], space["used"], space["full_copies"],
                  len(space["snapshots"]), space.get("store_size"), space.get("store_free")]
        if store == REMOTE:
            columns += ", errors"
            values.append(json.dumps(space.get("errors") or []))
        self.db.execute(
            f"INSERT OR REPLACE INTO {count} ({columns}) "
            f"VALUES ({', '.join('?' * len(values))})",
            values,
        )
        self.db.execute(f"DELETE FROM {snapshots} WHERE id_task = ?", (task,))
        self.db.executemany(
            f"INSERT INTO {snapshots} (id_task, snapshot, added, freed, full_copy, dt_counted) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(task, s["name"], s["added"], s["freed"], s["full_copy"], space["dt_counted"])
             for s in space["snapshots"]],
        )
        if store == LOCAL:
            self.db.execute("DELETE FROM changing_file WHERE id_task = ?", (task,))
            self.db.executemany(
                "INSERT INTO changing_file (id_task, path, size, changed, compared, copies) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [(task, f["path"], f["size"], f["changed"], f["compared"], f["copies"])
                 for f in space.get("changing", [])],
            )

    def last_space(self, store: str = LOCAL) -> dict[str, dict]:
        """Per task its last counting of the space on *store*: ``used``,
        ``full_copies``, ``snapshots`` (their number), ``store_size``,
        ``store_free`` and ``dt_counted``; for the remote store also ``errors``,
        what it could not count. A figure not counted is None."""
        count, _ = _SPACE_TABLES[store]
        keys = ["dt_counted", "used", "full_copies", "snapshots", "store_size", "store_free"]
        if store == REMOTE:
            keys.append("errors")
        rows = self.db.execute(
            f"""SELECT id_task, {', '.join(keys)}
               FROM {count} AS c
               WHERE dt_counted = (SELECT MAX(dt_counted) FROM {count}
                                   WHERE id_task = c.id_task)"""
        ).fetchall()
        spaces = {row[0]: dict(zip(keys, row[1:], strict=True)) for row in rows}
        if store == REMOTE:
            for space in spaces.values():
                space["errors"] = json.loads(space["errors"] or "[]")
        return spaces

    def store_samples(self, since: float, store: str = LOCAL) -> list[tuple[float, int, int]]:
        """The size and free space of the file system of *store* as each count
        since *since* found it, oldest first: (dt_counted, store_size,
        store_free)."""
        count, _ = _SPACE_TABLES[store]
        return self.db.execute(
            f"SELECT dt_counted, store_size, store_free FROM {count} "
            "WHERE dt_counted >= ? AND store_size IS NOT NULL AND store_free IS NOT NULL "
            "ORDER BY dt_counted",
            (since,),
        ).fetchall()

    def store_warning(self, store: str = LOCAL) -> tuple[float | None, float | None]:
        """When the warning that *store* fills up began, and when it was last
        emailed; (None, None) when it is not on."""
        row = self.db.execute(
            "SELECT dt_warned, dt_emailed FROM store_warning_state WHERE store = ?", (store,)
        ).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def set_store_warning(self, dt_warned: float | None, dt_emailed: float | None,
                          store: str = LOCAL) -> None:
        """Store the state of the warning that *store* fills up."""
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO store_warning_state (store, dt_warned, dt_emailed) "
                "VALUES (?, ?, ?)",
                (store, dt_warned, dt_emailed),
            )

    # ------------------------------------------------------------------
    # Whether a store is the one used before (store_marker.py)
    # ------------------------------------------------------------------

    def store_marker(self, store: str) -> dict:
        """What is known of the store at the path *store*: whether it is
        ``marked``, whether it is ``accepted`` without its marker, and
        ``dt_missing``, since when it is refused, or None."""
        row = self.db.execute(
            "SELECT marked, accepted, dt_missing FROM store_marker WHERE store = ?",
            (_store_path(store),),
        ).fetchone() or (0, 0, None)
        return {"marked": bool(row[0]), "accepted": bool(row[1]), "dt_missing": row[2]}

    def store_was_used(self, which: str, store: str) -> bool:
        """Whether the run history has a backup (for the local store) or a sync
        (for the remote store) to the path *store* that succeeded."""
        return self.db.execute(
            """SELECT 1 FROM task_run WHERE id_step = ? AND success_step = 1
               AND rtrim(dir_to, '/') = ? LIMIT 1""",
            ("backup" if which == LOCAL else "sync", _store_path(store)),
        ).fetchone() is not None

    def mark_store(self, store: str) -> None:
        """The store has its marker."""
        self._set_store_marker(store, marked=1, accepted=0, dt_missing=None)

    def miss_store(self, store: str) -> None:
        """The store is refused: its marker is not there."""
        known = self.store_marker(store)
        self._set_store_marker(store, marked=int(known["marked"]), accepted=0,
                               dt_missing=known["dt_missing"] or time.time())

    def accept_store(self, store: str) -> None:
        """The store may be used without its marker; the next backup leaves a new one."""
        self._set_store_marker(store, marked=0, accepted=1, dt_missing=None)

    def _set_store_marker(self, store: str, marked: int, accepted: int,
                          dt_missing: float | None) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO store_marker VALUES (?, ?, ?, ?)",
                            (_store_path(store), marked, accepted, dt_missing))

    # ------------------------------------------------------------------
    # Whether a source has no files any more (backup_task.py)
    # ------------------------------------------------------------------

    def empty_source(self, task: str, source: str) -> dict:
        """What is known of the *source* of *task*: whether it is ``accepted``
        without files, and ``dt_empty``, since when no backup is made of it as
        it has none, or None. Another source of the task than the one that was
        empty is not known."""
        row = self.db.execute(
            "SELECT accepted, dt_empty FROM empty_source WHERE id_task = ? AND source = ?",
            (task, _store_path(source)),
        ).fetchone() or (0, None)
        return {"accepted": bool(row[0]), "dt_empty": row[1]}

    def miss_source(self, task: str, source: str) -> None:
        """No backup is made of the source: it has no files."""
        since = self.empty_source(task, source)["dt_empty"] or time.time()
        self._set_empty_source(task, source, accepted=0, dt_empty=since)

    def accept_source(self, task: str, source: str) -> None:
        """The next backup of the task may be of a source without files."""
        self._set_empty_source(task, source, accepted=1, dt_empty=None)

    def source_backed_up(self, task: str) -> None:
        """A backup of the task was made: nothing is wrong with its source, and
        it was accepted for this backup only."""
        with self.db:
            self.db.execute("DELETE FROM empty_source WHERE id_task = ?", (task,))

    def _set_empty_source(self, task: str, source: str, accepted: int,
                          dt_empty: float | None) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO empty_source VALUES (?, ?, ?, ?)",
                            (task, _store_path(source), accepted, dt_empty))

    def snapshot_space(self, task: str, store: str = LOCAL) -> list[dict]:
        """The task's snapshots on *store* as last counted, newest first:
        ``snapshot``, ``added``, ``freed``, ``full_copy`` and ``dt_counted``."""
        _, snapshots = _SPACE_TABLES[store]
        rows = self.db.execute(
            "SELECT snapshot, added, freed, full_copy, dt_counted FROM " + snapshots + " "
            "WHERE id_task = ? ORDER BY snapshot DESC",
            (task,),
        ).fetchall()
        keys = ("snapshot", "added", "freed", "full_copy", "dt_counted")
        return [dict(zip(keys, row, strict=True)) for row in rows]

    def changing_files(self, task: str) -> list[ChangingFile]:
        """The large files of the task that keep changing, as last counted, the
        ones that take the most first."""
        rows = self.db.execute(
            "SELECT path, size, changed, compared, copies FROM changing_file "
            "WHERE id_task = ? ORDER BY copies DESC, path", (task,))
        return [ChangingFile(*row) for row in rows]

    def _insert_run(self, task_status: dict, interrupted: bool) -> None:
        """Insert one row per step of a run; the caller commits."""
        for step in task_status["steps"]:
            self.db.execute(
                f"INSERT INTO task_run ({_COLUMNS}) VALUES ({', '.join('?' * 14)})",
                (
                    task_status["name"],
                    task_status["dt_task_start"],
                    task_status.get("dt_task_end"),
                    task_status["success"],
                    step["step"],
                    step["dt_start"],
                    step.get("dt_end"),
                    step["success"],
                    step.get("dir_from", ""),
                    step.get("dir_to", ""),
                    step.get("time_elapsed", ""),
                    step.get("skip_reason", None),
                    1 if interrupted else 0,
                    1 if task_status.get("stopped") else 0,
                ),
            )

    def _close_counting_run(self, id_task: str, dt_task_start: float,
                            dt_step_start: float | None, steps: list[dict]) -> None:
        """Store a run that stopped while it counted the space as the run it
        was: its backup, retention and sync ended, so whether it succeeded is
        known, and it is not an interrupted run. The counting is marked
        interrupted."""
        steps = [s for s in steps if s["step"] != SPACE_STEP]
        steps.append({
            "step": SPACE_STEP,
            "success": False,
            "dt_start": dt_step_start or dt_task_start,
            "skip_reason": INTERRUPTED_STEP,
        })
        success = all(s.get("success") for s in steps if s["step"] in STEPS)
        status = {"name": id_task, "dt_task_start": dt_task_start,
                  "dt_task_end": dt_step_start, "success": success, "steps": steps}
        with self.db:
            self._insert_run(status, interrupted=False)
            self.db.execute(
                "DELETE FROM run_open WHERE id_task = ? AND dt_task_start = ?",
                (id_task, dt_task_start),
            )
        logger.warning("Counting the space of task '%s' was interrupted; its run is stored",
                       id_task)

    # ------------------------------------------------------------------
    # Runs that have not ended, and runs that were interrupted
    # ------------------------------------------------------------------

    def open_run(self, task_status: dict) -> None:
        """Write down a run that is going: the step it is on and the steps it
        finished. Called when the run starts and as each step starts and ends.

        Args:
            task_status (dict): The status of ``BackupTask``, with ``step`` (the
                step it is on, or None) and ``lock_path`` added.
        """
        current = task_status.get("step")
        steps = [_json_step(step) for step in task_status["steps"]]
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO run_open VALUES (?, ?, ?, ?, ?, ?)",
                (
                    task_status["name"],
                    task_status["dt_task_start"],
                    current["step"] if current else None,
                    current["dt_start"] if current else None,
                    json.dumps(steps),
                    task_status.get("lock_path"),
                ),
            )

    def close_interrupted_runs(self, is_running: Callable[[str | None], bool]) -> list[str]:
        """Store the open runs that are no longer going as interrupted runs.

        A run is open from its start to its end. An open run whose task lock no
        process holds was interrupted: by a restart of the server, or an error
        that stopped the run. It goes into the history with the steps it
        finished, the step it was on as failed, and the steps after it as not
        run; and it becomes a notice for the next report.

        Args:
            is_running: Tells from the run's lock file whether a process still
                holds it, as a run from the command line may.

        Returns:
            The names of the tasks whose run was interrupted.
        """
        rows = self.db.execute(
            "SELECT id_task, dt_task_start, id_step, dt_step_start, steps, lock_path FROM run_open"
        ).fetchall()
        closed = []
        for id_task, dt_task_start, id_step, dt_step_start, steps_json, lock_path in rows:
            if is_running(lock_path):
                continue
            steps = json.loads(steps_json or "[]")
            done = {step["step"] for step in steps}
            if id_step == SPACE_STEP or (id_step is None and set(STEPS) <= done):
                # Only the counting of the space stopped: the run did its work
                self._close_counting_run(id_task, dt_task_start, dt_step_start, steps)
                continue
            current = id_step or next((s for s in STEPS if s not in done), STEPS[-1])
            steps.append({
                "step": current,
                "success": False,
                "dt_start": dt_step_start or dt_task_start,
                "skip_reason": INTERRUPTED_STEP,
            })
            for step in STEPS:
                if step not in done and step != current:
                    steps.append({
                        "step": step,
                        "success": False,
                        "dt_start": dt_step_start or dt_task_start,
                        "skip_reason": NOT_REACHED_STEP,
                    })
            status = {"name": id_task, "dt_task_start": dt_task_start, "success": False,
                      "steps": steps}
            with self.db:
                self._insert_run(status, interrupted=True)
                self.db.execute(
                    "DELETE FROM run_open WHERE id_task = ? AND dt_task_start = ?",
                    (id_task, dt_task_start),
                )
                self.db.execute(
                    "INSERT INTO notice (kind, id_task, dt, detail) VALUES (?, ?, ?, ?)",
                    ("interrupted", id_task, dt_task_start, current),
                )
            logger.warning("The run of task '%s' was interrupted during the %s step", id_task,
                           current)
            closed.append(id_task)
        return closed

    # ------------------------------------------------------------------
    # Missed runs
    # ------------------------------------------------------------------

    def last_run_start(self, task: str) -> float | None:
        """When the last run of *task* started, ended or not; None if it never ran."""
        row = self.db.execute(
            """SELECT MAX(dt) FROM (
                   SELECT MAX(dt_task_start) AS dt FROM task_run WHERE id_task = ?
                   UNION ALL
                   SELECT MAX(dt_task_start) FROM run_open WHERE id_task = ?)""",
            (task, task),
        ).fetchone()
        return row[0]

    def add_missed_run(self, task: str, dt: float, reason: str) -> bool:
        """Note that the schedule should have started *task* at *dt*, and did not.

        Missed runs of one task count as one: a missed run replaces an earlier
        one of the same task that is still on the dashboard.

        Args:
            task: The task.
            dt: When the schedule should have started it (Unix time).
            reason: Why it did not: ``down`` (the server was not running),
                ``late`` (the scheduler would have started it too late),
                ``busy`` (the task's previous run was still going) or
                ``queued`` (it was still waiting for another task's run).

        Returns:
            True when it was noted; False when this run was noted already.
        """
        with self.db:
            if self.db.execute(
                "SELECT 1 FROM notice WHERE kind = 'missed' AND id_task = ? AND dt = ?", (task, dt)
            ).fetchone():
                return False
            self.db.execute(
                """UPDATE notice SET dt_dismissed = ?
                   WHERE kind = 'missed' AND id_task = ? AND dt_dismissed IS NULL""",
                (time.time(), task),
            )
            self.db.execute(
                "INSERT INTO notice (kind, id_task, dt, detail) VALUES ('missed', ?, ?, ?)",
                (task, dt, reason),
            )
        logger.warning("The scheduled run of task '%s' at %s did not run (%s)", task, dt, reason)
        return True

    def missed_runs(self) -> list[dict]:
        """The missed runs to warn of: not dismissed, and the task has not run since.

        Returns:
            Dicts with ``id``, ``task``, ``dt`` and ``reason``, oldest first.
        """
        rows = self.db.execute(
            """SELECT n.id, n.id_task, n.dt, n.detail FROM notice n
               WHERE n.kind = 'missed' AND n.dt_dismissed IS NULL
                 AND NOT EXISTS (SELECT 1 FROM task_run r
                                 WHERE r.id_task = n.id_task AND r.dt_task_start >= n.dt)
                 AND NOT EXISTS (SELECT 1 FROM run_open o
                                 WHERE o.id_task = n.id_task AND o.dt_task_start >= n.dt)
               ORDER BY n.dt, n.id_task"""
        ).fetchall()
        return [{"id": r[0], "task": r[1], "dt": r[2], "reason": r[3]} for r in rows]

    def dismiss_missed_runs(self, ids: list[int]) -> None:
        """Stop warning of these missed runs."""
        with self.db:
            self.db.executemany(
                "UPDATE notice SET dt_dismissed = ? WHERE id = ? AND kind = 'missed'",
                [(time.time(), i) for i in ids],
            )

    # ------------------------------------------------------------------
    # From when the history counts the runs
    # ------------------------------------------------------------------

    def count_runs_from(self, moment: float | None, task: str | None = None) -> None:
        """Let the history count the runs that start after *moment*, or every run with None: of
        *task*, or of all tasks, in place of what was chosen for one. No run is deleted."""
        with self.db:
            if task is None:
                self.db.execute("DELETE FROM count_from")
            self.db.execute("INSERT OR REPLACE INTO count_from VALUES (?, ?)",
                            (task or "", moment or 0))

    # ------------------------------------------------------------------
    # The next report
    # ------------------------------------------------------------------

    def unreported_notices(self) -> list[dict]:
        """Interrupted and missed runs that no report mentioned yet.

        Returns:
            Dicts with ``id``, ``kind``, ``task``, ``dt`` and ``detail``, oldest first.
        """
        rows = self.db.execute(
            """SELECT id, kind, id_task, dt, detail FROM notice
               WHERE dt_reported IS NULL ORDER BY dt, id_task"""
        ).fetchall()
        return [{"id": r[0], "kind": r[1], "task": r[2], "dt": r[3], "detail": r[4]} for r in rows]

    def mark_reported(self, ids: list[int]) -> None:
        """A report mentioned these notices."""
        with self.db:
            self.db.executemany(
                "UPDATE notice SET dt_reported = ? WHERE id = ?", [(time.time(), i) for i in ids]
            )

    # ------------------------------------------------------------------
    # The weekly summary
    # ------------------------------------------------------------------

    def runs_between(self, start: float, end: float) -> list[dict]:
        """The runs that started from *start* up to *end*, oldest first.

        Returns:
            Dicts with ``task``, ``dt`` (the start), ``success``, ``interrupted``,
            ``stopped`` (by a person, see ``stop.py``) and ``failed_steps``:
            each step that did not succeed, as a dict with ``step`` and
            ``reason`` (None when the step gave none).
        """
        rows = self.db.execute(
            """SELECT id_task, dt_task_start, MIN(success_task), MAX(COALESCE(interrupted, 0)),
                      MAX(COALESCE(stopped, 0))
               FROM task_run WHERE dt_task_start >= ? AND dt_task_start < ?
               GROUP BY id_task, dt_task_start ORDER BY dt_task_start, id_task""",
            (start, end),
        ).fetchall()
        runs = {
            (r[0], r[1]): {"task": r[0], "dt": r[1], "success": bool(r[2]),
                           "interrupted": bool(r[3]), "stopped": bool(r[4]), "failed_steps": []}
            for r in rows
        }
        failed = self.db.execute(
            """SELECT id_task, dt_task_start, id_step, skip_reason FROM task_run
               WHERE dt_task_start >= ? AND dt_task_start < ? AND success_step = 0
               ORDER BY dt_step_start""",
            (start, end),
        ).fetchall()
        for task, dt, step, reason in failed:
            runs[(task, dt)]["failed_steps"].append({"step": step, "reason": reason})
        return list(runs.values())

    def notices_between(self, start: float, end: float) -> list[dict]:
        """The interrupted and missed runs from *start* up to *end*, oldest first,
        in the form of ``unreported_notices``."""
        rows = self.db.execute(
            """SELECT id, kind, id_task, dt, detail FROM notice
               WHERE dt >= ? AND dt < ? ORDER BY dt, id_task""",
            (start, end),
        ).fetchall()
        return [{"id": r[0], "kind": r[1], "task": r[2], "dt": r[3], "detail": r[4]} for r in rows]

    def last_summary(self) -> float | None:
        """When the last weekly summary was sent, or None before the first."""
        row = self.db.execute("SELECT dt_sent FROM summary WHERE id = 1").fetchone()
        return row[0] if row else None

    def set_last_summary(self, dt: float) -> None:
        """A weekly summary was sent at *dt*, or the summaries start counting from it."""
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO summary (id, dt_sent) VALUES (1, ?)", (dt,))

    def get_tasks_last_success(self) -> dict:
        """When each task last ran successfully as a whole: backup, retention
        and sync. A run in which one step failed does not count.

        Returns:
            dict: Per task the start of its last successful run (Unix time).
        """
        rows = self.db.execute(
            """SELECT id_task, MAX(dt_task_start) FROM task_run
               WHERE success_task = 1 AND COALESCE(interrupted, 0) = 0
               GROUP BY id_task"""
        ).fetchall()
        return dict(rows)

    # ------------------------------------------------------------------
    # The warning when backups stopped
    # ------------------------------------------------------------------

    def last_success_ends(self) -> dict[str, tuple[float | None, float | None]]:
        """Per task: when its last run that succeeded as a whole ended, and when
        its last backup step that succeeded ended, whatever came after it.

        Returns:
            Per task ``(whole, backup)``, each Unix time or None.
        """
        whole = dict(self.db.execute(
            """SELECT id_task, MAX(COALESCE(dt_task_end, dt_task_start)) FROM task_run
               WHERE success_task = 1 AND COALESCE(interrupted, 0) = 0 GROUP BY id_task"""
        ).fetchall())
        backup = dict(self.db.execute(
            """SELECT id_task, MAX(COALESCE(dt_step_end, dt_step_start)) FROM task_run
               WHERE id_step = 'backup' AND success_step = 1 GROUP BY id_task"""
        ).fetchall())
        return {task: (whole.get(task), backup.get(task)) for task in set(whole) | set(backup)}

    def first_run_starts(self) -> dict[str, float]:
        """When each task first started a run."""
        return dict(self.db.execute(
            "SELECT id_task, MIN(dt_task_start) FROM task_run GROUP BY id_task"
        ).fetchall())

    def stale_states(self) -> dict[str, dict]:
        """What the warning knows per task: ``first_seen`` (when it started
        watching the task), ``dt_late`` (when the task went over its limit, or
        None) and ``dt_emailed`` (when it last emailed about it, or None)."""
        rows = self.db.execute(
            "SELECT id_task, dt_first_seen, dt_late, dt_emailed FROM stale"
        ).fetchall()
        return {r[0]: {"first_seen": r[1], "dt_late": r[2], "dt_emailed": r[3]} for r in rows}

    def set_stale_state(self, task: str, first_seen: float, dt_late: float | None,
                        dt_emailed: float | None) -> None:
        """Store what the warning knows about *task*; see ``stale_states``."""
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO stale VALUES (?, ?, ?, ?)",
                (task, first_seen, dt_late, dt_emailed),
            )

    # ------------------------------------------------------------------
    # Restores
    # ------------------------------------------------------------------

    def start_restore(self, task: str, dt_start: float, snapshot: str, path: str,
                      dir_to: str, mode: str, remote: bool = False) -> int:
        """Write down a restore as it starts, *remote* when it is from the remote store; returns
        its id for ``end_restore``."""
        with self.db:
            cursor = self.db.execute(
                """INSERT INTO restore_run (id_task, dt_start, snapshot, path, dir_to, mode,
                                            remote)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (task, dt_start, snapshot, path, dir_to, mode, 1 if remote else 0),
            )
        return cursor.lastrowid

    def end_restore(self, id_restore: int, status: dict) -> None:
        """Store how a restore ended: ``success``, ``dt_end``, ``files``,
        ``bytes`` and ``message`` of ``Restore.run``."""
        with self.db:
            self.db.execute(
                """UPDATE restore_run SET dt_end = ?, success = ?, files = ?, bytes = ?,
                   message = ? WHERE id = ?""",
                (status.get("dt_end") or time.time(), 1 if status.get("success") else 0,
                 status.get("files"), status.get("bytes"), status.get("message"),
                 id_restore),
            )

    def close_open_restores(self) -> int:
        """Store the restores that did not end as interrupted: only the web app
        restores, one run at a time, so none is going when this is called.

        Returns:
            How many there were.
        """
        with self.db:
            cursor = self.db.execute(
                """UPDATE restore_run SET success = 0, message = ?
                   WHERE dt_end IS NULL AND success IS NULL""",
                (INTERRUPTED_RESTORE,),
            )
        return cursor.rowcount


    # ------------------------------------------------------------------
    # Checks
    # ------------------------------------------------------------------

    def start_check(self, task: str, dt_start: float, snapshot: str, against: str,
                    monthly: bool = False) -> int:
        """Write down a check as it starts; returns its id for ``end_check``."""
        with self.db:
            cursor = self.db.execute(
                """INSERT INTO check_run (id_task, dt_start, snapshot, against, monthly)
                   VALUES (?, ?, ?, ?, ?)""",
                (task, dt_start, snapshot, against, 1 if monthly else 0),
            )
        return cursor.lastrowid

    def end_check(self, id_check: int, status: dict) -> None:
        """Store how a check ended, from the status of ``Check.run``."""
        with self.db:
            self.db.execute(
                """UPDATE check_run SET dt_end = ?, success = ?, completed = ?, stopped = ?,
                   files = ?, bytes = ?, faults = ?, changed = ?, differences = ?, more = ?,
                   message = ? WHERE id = ?""",
                (status.get("dt_end") or time.time(), 1 if status.get("success") else 0,
                 1 if status.get("completed") else 0, 1 if status.get("stopped") else 0,
                 status.get("files"), status.get("bytes"), status.get("faults"),
                 status.get("changed"), json.dumps(status.get("differences") or []),
                 status.get("more") or 0, status.get("message"), id_check),
            )

    def monthly_check_since(self, since: float) -> bool:
        """Whether a monthly check started at or after *since*, epoch seconds,
        ended or not."""
        row = self.db.execute(
            "SELECT 1 FROM check_run WHERE monthly = 1 AND dt_start >= ? LIMIT 1", (since,),
        ).fetchone()
        return row is not None

    def close_open_checks(self) -> int:
        """Store the checks that did not end as interrupted: only the web app
        checks, one run at a time, so none is going when this is called.

        Returns:
            How many there were.
        """
        with self.db:
            cursor = self.db.execute(
                """UPDATE check_run SET success = 0, completed = 0, message = ?
                   WHERE dt_end IS NULL AND success IS NULL""",
                (INTERRUPTED_CHECK,),
            )
        return cursor.rowcount

    def check(self, id_check: int) -> dict | None:
        """One check, with its differences, or None when there is none by that id."""
        rows = self._checks("WHERE id = ?", (id_check,))
        return rows[0] if rows else None

    def checks(self, task: str | None = None, limit: int = 50) -> list[dict]:
        """The latest checks, of *task* or of all tasks, newest first."""
        where, params = ("WHERE id_task = ?", (task,)) if task else ("", ())
        return self._checks(f"{where} ORDER BY dt_start DESC, id DESC LIMIT ?", (*params, limit))

    def last_checks(self, task: str) -> dict[str, dict]:
        """Per snapshot of *task*, its latest check that ended."""
        found: dict[str, dict] = {}
        for check in self._checks("WHERE id_task = ? AND dt_end IS NOT NULL "
                                  "ORDER BY dt_start DESC, id DESC", (task,)):
            found.setdefault(check["snapshot"], check)
        return found

    def unreported_checks(self) -> list[dict]:
        """The checks that ended and that no report or summary mentioned, oldest first."""
        return self._checks("WHERE dt_end IS NOT NULL AND dt_reported IS NULL "
                            "ORDER BY dt_start, id", ())

    def checks_between(self, start: float, end: float) -> list[dict]:
        """The checks that ended and started from *start* up to *end*, oldest first."""
        return self._checks("WHERE dt_end IS NOT NULL AND dt_start >= ? AND dt_start < ? "
                            "ORDER BY dt_start, id", (start, end))

    def mark_checks_reported(self, ids: list[int]) -> None:
        """A report or summary mentioned these checks."""
        with self.db:
            self.db.executemany("UPDATE check_run SET dt_reported = ? WHERE id = ?",
                                [(time.time(), i) for i in ids])

    def _checks(self, clause: str, params: tuple) -> list[dict]:
        rows = self.db.execute(
            f"""SELECT id, id_task, dt_start, dt_end, success, completed, stopped, snapshot,
                       against, monthly, files, bytes, faults, changed, differences, more,
                       message, dt_reported
                FROM check_run {clause}""",
            params,
        ).fetchall()
        keys = ("id", "task", "dt_start", "dt_end", "success", "completed", "stopped",
                "snapshot", "against", "monthly", "files", "bytes", "faults", "changed",
                "differences", "more", "message", "dt_reported")
        checks = []
        for row in rows:
            check = dict(zip(keys, row, strict=True))
            for key in ("success", "completed", "stopped", "monthly"):
                check[key] = bool(check[key]) if check[key] is not None else None
            check["differences"] = json.loads(check["differences"] or "[]")
            for key in ("files", "bytes", "faults", "changed", "more"):
                check[key] = check[key] or 0
            check["interrupted"] = check["message"] == INTERRUPTED_CHECK
            checks.append(check)
        return checks


def _store_path(store: str) -> str:
    """A store's path without the slashes at its end, which make no other store of it."""
    return store.rstrip("/")


def _json_step(step: dict) -> dict:
    """The part of a finished step that is stored with an open run: what the
    history shows, without the path of its log file."""
    keys = ("step", "success", "dt_start", "dt_end", "dir_from", "dir_to", "time_elapsed",
            "skip_reason")
    return {key: step[key] for key in keys if key in step}
