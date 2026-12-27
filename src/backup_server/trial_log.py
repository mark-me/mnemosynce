"""The trials of a restore in the run history (``trial_run``, ``trial``, ``settings_trial``),
apart from the backup runs, as a check is. ``LogDB.trials`` is one of these.

What every trial has is in columns. What the kind of trial adds, such as the files and the
databases, is JSON in ``result``. The trial of the settings has no task: its ``id_task`` is empty.
"""

import json
import sqlite3
import time

INTERRUPTED_TRIAL = "Interrupted: Mnemosynce stopped during the trial"
#: The columns that a status has under the same name
_FLAGS = ("success", "completed", "stopped", "nothing")
_COLUMNS = ("id", "id_task", "dt_start", "dt_end", *_FLAGS, "monthly", "faults", "message",
            "result", "dt_reported")
_SELECTED = ", ".join(f'"{name}"' for name in _COLUMNS)  # "nothing" is a word of SQL
_OWN = {"id", "task", "monthly", "dt_start", "dt_end", "faults", "message", *_FLAGS}


class TrialLog:
    """The table ``trial_run`` of the run history."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def create(self) -> None:
        """Make the table. A row without ``dt_end`` is a trial that is going, or was interrupted;
        ``dt_reported`` is when a report or summary mentioned it."""
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS trial_run
            (   id              INTEGER PRIMARY KEY AUTOINCREMENT,
                id_task         TEXT,
                dt_start        REAL,
                dt_end          REAL,
                success         INTEGER,
                completed       INTEGER,
                stopped         INTEGER,
                "nothing"       INTEGER,
                monthly         INTEGER,
                faults          INTEGER,
                message         TEXT,
                result          TEXT,
                dt_reported     REAL
            )"""
        )

    def start(self, task: str, dt_start: float, monthly: bool = False) -> int:
        """Write down a trial as it starts; returns its id for ``end``."""
        with self._db:
            return self._db.execute(
                "INSERT INTO trial_run (id_task, dt_start, monthly) VALUES (?, ?, ?)",
                (task, dt_start, int(monthly))).lastrowid

    def end(self, id_trial: int, status: dict) -> None:
        """Store how a trial ended, from the status of ``TrialRun.run``."""
        result = {name: value for name, value in status.items() if name not in _OWN}
        with self._db:
            self._db.execute(
                """UPDATE trial_run SET dt_end = ?, success = ?, completed = ?, stopped = ?,
                   "nothing" = ?, faults = ?, message = ?, result = ? WHERE id = ?""",
                (status.get("dt_end") or time.time(), *(int(bool(status[f])) for f in _FLAGS),
                 status["faults"], status["message"], json.dumps(result), id_trial))

    def close_open(self) -> int:
        """Store the trials that did not end as interrupted: only the web app tries, one run at a
        time, so none is going when this is called. Returns how many there were."""
        with self._db:
            return self._db.execute(
                "UPDATE trial_run SET success = 0, completed = 0, message = ? "
                "WHERE dt_end IS NULL AND success IS NULL", (INTERRUPTED_TRIAL,)).rowcount

    def monthly_since(self, since: float) -> bool:
        """Whether a monthly trial started at or after *since*, epoch seconds, ended or not."""
        return self._db.execute(
            "SELECT 1 FROM trial_run WHERE monthly = 1 AND dt_start >= ? LIMIT 1",
            (since,)).fetchone() is not None

    def get(self, id_trial: int) -> dict | None:
        """One trial with its result, or None when there is none by that id."""
        found = self._read("WHERE id = ?", id_trial)
        return found[0] if found else None

    def latest(self) -> dict[str, dict]:
        """Per task, and ``""`` for the settings, the last trial that ended and nobody stopped."""
        return {trial["task"]: trial for trial in self._read(
            "WHERE dt_end IS NOT NULL AND stopped = 0 ORDER BY dt_start, id")}

    def unreported(self) -> list[dict]:
        """The trials that ended and that no report or summary mentioned, oldest first."""
        return self._read("WHERE dt_end IS NOT NULL AND dt_reported IS NULL ORDER BY dt_start, id")

    def between(self, start: float, end: float) -> list[dict]:
        """The trials that ended and started from *start* up to *end*, oldest first."""
        return self._read("WHERE dt_end IS NOT NULL AND dt_start >= ? AND dt_start < ? "
                          "ORDER BY dt_start, id", start, end)

    def mark_reported(self, ids: list[int]) -> None:
        """A report or summary mentioned these trials."""
        with self._db:
            self._db.executemany("UPDATE trial_run SET dt_reported = ? WHERE id = ?",
                                 [(time.time(), i) for i in ids])

    def _read(self, clause: str, *params) -> list[dict]:
        """The trials as their status was, each with its ``id``, and whether it was
        ``interrupted``."""
        trials = []
        for row in self._db.execute(f"SELECT {_SELECTED} FROM trial_run {clause}", params):
            trial = dict(zip(_COLUMNS, row, strict=True))
            trial |= {flag: bool(trial[flag]) for flag in (*_FLAGS, "monthly")}
            trial["task"] = trial.pop("id_task") or ""
            trial["faults"] = trial["faults"] or 0
            trial["interrupted"] = trial["message"] == INTERRUPTED_TRIAL
            trials.append({**json.loads(trial.pop("result") or "{}"), **trial})
        return trials
