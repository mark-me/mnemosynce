"""Shared run state for the progress view.

A single RunState instance tracks whether a backup is currently running,
collects log lines as they arrive, and records which steps have completed.

Both the scheduler thread (writer) and the SSE stream (reader) access this
object.  All mutations are protected by a threading.Lock so reads from the
Flask request thread are always consistent.

The log buffer is capped at MAX_LINES to avoid unbounded memory growth.

Besides the log, the state tracks progress for the progress bars: which task
of how many is running, when each step started, the expected duration of the
backup step (from earlier runs), and the sync step's own progress, which the
sync script writes to a small file (see ``read_sync_progress``).
"""

import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from backup_server.config_file import bandwidth_limit_bytes
from web.clock import show_time

MAX_LINES = 2000

# Step names in execution order — used to derive status badges
STEP_NAMES = ("backup", "retention", "sync", "space")
# The steps of a restore: one from the local store (see backup_server.restore)
# has no "fetch" (see backup_server.remote_restore). And the one step of a check
# of a snapshot (see backup_server.check)
RESTORE_STEPS = ("fetch", "restore")
CHECK_STEPS = ("check",)
# And that of a trial of a restore (see backup_server.trial_run)
TRIAL_STEPS = ("trial",)
_KIND_STEPS = {"restore": ("restore",), "check": CHECK_STEPS, "trial": TRIAL_STEPS}


@dataclass
class StepStatus:
    """Track the progress state for a single backup step.

    This records whether the step is pending, running, succeeded, or failed,
    and captures simple string timestamps for when it started and ended.

    Attributes:
        name (str): The logical name of the step, such as "backup" or "sync".
        state (str): The current state of the step: "pending", "running", "success", "failed",
            "stopped" (by a person) or "skipped".
        started (str | None): The time the step entered the running state, or None if not started.
        ended (str | None): The time the step finished, or None if it has not yet completed.
    """
    name: str
    state: str = "pending"   # pending | running | success | failed | stopped | skipped
    started: str | None = None
    ended: str | None = None
    # Epoch seconds, for progress computed against the server's clock
    started_at: float | None = None
    ended_at: float | None = None


@dataclass
class RunState:
    """Hold shared backup run progress for use by the live progress view.

    This tracks whether a backup is active, which task is running, the
    overall timing and success state, and a rolling buffer of log lines
    and per-step status that can be safely read from other threads.

    Attributes:
        active (bool): Whether a backup run is currently in progress.
        task_name (str | None): A short label for the task being executed.
        started (str | None): The time the current run started, or None if idle.
        ended (str | None): The time the current run finished, or None if still running.
        success (str | None): True if the last run finished successfully, False if it
            failed, or None if unknown.
        steps (list): An ordered list of StepStatus objects describing each logical step in the run.
        _lines (list): The buffered log lines associated with the current or last run.
        _lock (threading.Lock): A threading lock that guards all mutations and reads of the state.
        _seq (int): A monotonically increasing sequence number used by readers to fetch
            incremental updates.
    """
    active: bool = False
    # Names this run, so a Stop clicked on a page of an earlier run stops nothing
    run: str | None = None
    # What runs: "backup", "restore" of a file or folder to its source, or
    # "check" of snapshots, or "trial" of a restore
    kind: str = "backup"
    task_name: str | None = None
    started: str | None = None
    ended: str | None = None
    success: str | None = None
    steps: list = field(default_factory=list)
    # Which task of how many is running (a run of all tasks runs them in turn)
    current_task: str | None = None
    task_index: int = 0
    tasks_total: int = 0
    # The tasks of this run in the order they run, and the result of each
    # task that ended: {task: success}, None for a task that was stopped
    tasks: list = field(default_factory=list)
    results: dict = field(default_factory=dict)
    # Expected seconds per task and step, from earlier runs: {task: {step: secs}}
    estimates: dict = field(default_factory=dict)
    # File the sync script writes its progress to during this run, and the
    # last progress read from it (the file is removed when the run ends)
    progress_file: str | None = None
    _sync: dict | None = None
    # A restore's or a check's progress: files and bytes dealt with, of how
    # many, and the path rsync is at
    _restore: dict | None = None
    # Whether a person asked to stop the run, and whether the one that ended was
    stopping: bool = False
    stopped: bool = False
    _lines: list = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    # Monotonically increasing sequence number — readers track where they are
    _seq: int = 0

    def start(
        self,
        task_name: str,
        estimates: dict | None = None,
        progress_file: str | None = None,
        tasks: list[str] | None = None,
        kind: str = "backup",
        steps: tuple[str, ...] | None = None,
    ) -> None:
        """Begin tracking a new backup run with an initial clean state.

        This marks the run as active, records the task name and start time,
        resets any previous results, and initialises step and log tracking.

        Args:
            task_name (str): A short identifier for the backup task being started.
            estimates (dict | None): Expected seconds per task and step,
                ``{task: {step: seconds}}``, for the progress bars.
            progress_file (str | None): File the sync script writes its
                progress to during this run.
            tasks (list[str] | None): The tasks this run runs, in order, so a
                reader can tell which are still to come.
            kind (str): "backup", "restore", "check" or "trial": a restore has the
                one step ``restore``, a check the one step ``check``, each with
                its progress (``restore_started``, ``check_started``), and a trial
                the one step ``trial``.
            steps (tuple[str, ...] | None): The steps of this run, when they
                are not those of its kind: of a restore that fetches first.
        """
        with self._lock:
            self.active = True
            self.run = str(time.time_ns())
            self.kind = kind
            self.task_name = task_name
            self.started = _now()
            self.ended = None
            self.success = None
            self.steps = [StepStatus(name=s)
                          for s in steps or _KIND_STEPS.get(kind, STEP_NAMES)]
            self.current_task = None
            self.task_index = 0
            self.tasks_total = 0
            self.tasks = list(tasks or [])
            self.results = {}
            self.estimates = estimates or {}
            self.progress_file = progress_file
            self._sync = None
            self._restore = None
            self.stopping = False
            self.stopped = False
            self._lines = []
            self._seq = 0

    def task_started(self, task: str, index: int, total: int) -> None:
        """Record that task *index* of *total* starts; its steps begin pending.

        Args:
            task: The task's name.
            index: Its position in this run, counted from 1.
            total: The number of tasks in this run.
        """
        with self._lock:
            self.current_task = task
            self.task_index = index
            self.tasks_total = total
            self.steps = [StepStatus(name=s) for s in _KIND_STEPS.get(self.kind, STEP_NAMES)]
            self._sync = None
            if self.kind == "check":
                self._restore = None

    def task_ended(self, task: str, success: bool, stopped: bool = False) -> None:
        """Record how a task of this run ended.

        A run goes on after a task that failed, and ends as a whole without
        an error, so the result of each task is what tells whether all went
        well. A task that was *stopped* did neither: its result is None.
        """
        with self._lock:
            self.results[task] = None if stopped else bool(success)

    def restore_started(self, files_total: int, bytes_total: int) -> None:
        """A restore counted what it puts back: *files_total* files of
        *bytes_total* bytes in all."""
        with self._lock:
            self._restore = {"files": 0, "bytes": 0, "files_total": files_total,
                             "bytes_total": bytes_total, "at": None}

    def restore_progress(self, files: int, size: int, at: str) -> None:
        """A restore dealt with *files* files of *size* bytes so far, and is at *at*."""
        with self._lock:
            if self._restore is not None:
                self._restore.update(files=files, bytes=size, at=at)

    # A check counts the snapshot first, then reads it: the same progress
    check_started = restore_started
    check_progress = restore_progress

    def stop_requested(self) -> None:
        """A person asked to stop the run; the progress view says it is stopping."""
        with self._lock:
            if self.active:
                self.stopping = True

    def finish(self, success: bool, stopped: bool = False) -> None:
        """Mark the current backup run as finished with a final outcome.

        This records the end time, sets the success flag, and marks the run
        as no longer active so readers know the run has completed.

        Args:
            success (bool): True if the run completed successfully, False if it failed.
            stopped (bool): Whether a person stopped it.
        """
        self._refresh_sync()  # the file is removed after the run
        with self._lock:
            self.progress_file = None
            self.active = False
            self.ended = _now()
            self.success = success
            self.stopped = stopped

    def add_line(self, line: str) -> None:
        """Append a new log line to the rolling buffer and bump the sequence.

        This maintains the buffer within the MAX_LINES cap and increments
        the sequence counter so readers can detect that new output is available.

        Args:
            line (str): The log message text to add to the current run.
        """
        with self._lock:
            if len(self._lines) >= MAX_LINES:
                self._lines.pop(0)
            self._lines.append(line)
            self._seq += 1

    def step_running(self, step_name: str) -> None:
        """Mark a named step as currently running and record its start time.

        This updates the matching step's state and timestamp so readers
        can see which part of the backup is in progress.

        Args:
            step_name (str): The logical name of the step entering the running state.
        """
        with self._lock:
            if self.kind == "restore":
                self._restore = None  # each of its steps counts from the start
            for s in self.steps:
                if s.name == step_name:
                    s.state = "running"
                    s.started = _now()
                    s.started_at = time.time()

    def step_skipped(self, step_name: str) -> None:
        """Mark a named step as skipped, because an earlier step failed or the
        task could not run."""
        with self._lock:
            for s in self.steps:
                if s.name == step_name:
                    s.state = "skipped"

    def step_done(self, step_name: str, success: bool, stopped: bool = False) -> None:
        """Mark a named step as finished and record its final outcome.

        This updates the matching step's state to success or failed and
        stores the time it completed so readers can see how it ended.

        Args:
            step_name (str): The logical name of the step that has finished.
            success (bool): True if the step completed successfully, False if it failed.
            stopped (bool): Whether it ended because a person stopped the run.
        """
        with self._lock:
            for s in self.steps:
                if s.name == step_name:
                    s.state = "success" if success else "stopped" if stopped else "failed"
                    s.ended = _now()
                    s.ended_at = time.time()

    def snapshot(self) -> dict:
        """Return a read-only snapshot of the current run state as a dictionary.

        This captures the active flag, timings, per-step statuses, and sequence
        number so callers can render a consistent view without holding the lock.

        Returns:
            dict: A serialisable dictionary representing the current run state.
        """
        self._refresh_sync()
        with self._lock:
            sync = self._sync if self._sync_started() else None
            return {
                "active": self.active,
                "run": self.run,
                "kind": self.kind,
                "task_name": self.task_name,
                "started": self.started,
                "ended": self.ended,
                "success": self.success,
                "steps": [
                    {"name": s.name, "state": s.state,
                     "started": s.started, "ended": s.ended,
                     "started_at": s.started_at, "ended_at": s.ended_at}
                    for s in self.steps
                ],
                "task": {
                    "name": self.current_task,
                    "index": self.task_index,
                    "total": self.tasks_total,
                },
                "tasks": list(self.tasks),
                "results": dict(self.results),
                "estimate": self.estimates.get(self.current_task, {}),
                "sync": sync,
                "restore": dict(self._restore) if self._restore and self.kind == "restore"
                else None,
                "check": dict(self._restore) if self._restore and self.kind == "check" else None,
                "stoppable": self.active and self._can_stop(),
                "stopping": self.stopping,
                "stopped": self.stopped,
                "now": time.time(),
                "seq": self._seq,
            }

    def _can_stop(self) -> bool:
        """Whether the run can be stopped now: a restore only while it fetches. The caller holds
        the lock."""
        return self.kind != "restore" or any(
            s.name == "fetch" and s.state in ("pending", "running") for s in self.steps)

    def _sync_started(self) -> bool:
        """Whether the current task's sync step started; the caller holds the lock."""
        return bool(self.current_task) and any(
            s.name == "sync" and s.state != "pending" for s in self.steps
        )

    def _refresh_sync(self) -> None:
        """Read the sync script's progress file and keep what it says.

        The file is read without holding the lock, which the backup thread
        needs for every log line. The result is kept only if the run is still
        on the same task, and the last result stays when the file has none
        (any more).
        """
        with self._lock:
            if not (self.progress_file and self._sync_started()):
                return
            path, task = self.progress_file, self.current_task
        fresh = read_sync_progress(path, task)
        if fresh is None:
            return
        with self._lock:
            if self.progress_file == path and self.current_task == task:
                self._sync = fresh

    def lines_from(self, seq: int) -> tuple[list[str], int]:
        """Return log lines after a given sequence number and the latest sequence.

        This lets callers efficiently fetch only new output since their last
        poll, using the sequence counter to compute the correct slice.

        Args:
            seq (int): The last sequence number the caller has seen.

        Returns:
            tuple[list[str], int]: A pair of the new log lines and the current sequence number.
        """
        with self._lock:
            current = len(self._lines)
            offset = max(0, current - (self._seq - seq))
            return list(self._lines[offset:]), self._seq


def read_sync_progress(path: str, task: str) -> dict | None:
    """Read the sync script's progress file for *task*.

    The script rewrites the file whole (write, then rename) with ``key=value``
    lines: ``task``, ``snapshots_total``, ``snapshots_done`` (sent completely),
    ``snapshots_failed``, ``snapshot``, ``files``, ``bytes``, ``speed`` (bytes
    per second, as rsync last measured it) and ``bwlimit`` (the limit set for
    the sync, as written in the configuration, or empty), given in bytes per
    second, or None for no limit.

    Args:
        path: The progress file.
        task: The task the caller shows; progress of another task is ignored.

    Returns:
        The progress with numbers as ints, or None when there is none for *task*.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    values = dict(
        line.split("=", 1) for line in text.splitlines() if "=" in line
    )
    if values.get("task") != task:
        return None
    result: dict = {"snapshot": values.get("snapshot") or None,
                    "bwlimit": bandwidth_limit_bytes(values.get("bwlimit", "")) or None}
    for key in ("snapshots_total", "snapshots_done", "snapshots_failed", "files", "bytes", "speed"):
        try:
            result[key] = int(values.get(key, "0"))
        except ValueError:
            result[key] = 0
    return result


def _now() -> str:
    """Return the current time in a compact, human-friendly string format.

    This is used to timestamp run and step events with a simple HH:MM:SS
    representation in the server's time zone, with the zone's abbreviation,
    suitable for display in the progress view.

    Returns:
        str: The current time formatted as ``HH:MM:SS CET``.
    """
    return show_time(datetime.now(tz=UTC))


# Module-level singleton — imported by scheduler and routes
state = RunState()
