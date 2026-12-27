import contextlib
import fcntl
import hashlib
import logging
import os
import posixpath
import shlex
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from . import pins
from .config_file import DEFAULT_BEFORE_BACKUP_TIMEOUT, exclude_list
from .database import REMOTE, STEPS, LogDB
from .dumps import (
    before_name,
    dump_command,
    dump_excludes,
    dump_name,
    dump_path,
    each_before,
    is_dump_settings,
    source_dir,
)
from .large_files import Changes
from .locations import store_excludes
from .remote import remote, why_not_used
from .retention import Policy, doubtful_dates, last_left, remember
from .space import NO_SNAPSHOT, REMOTE_SCRIPT, SPACE_STEP, count_task, parse_remote
from .stop import NOT_RUN_STEP, PREVIOUS_FAILED, STOPPED_SPACE, STOPPED_STEP, Stopped, StopSignal
from .store_marker import open_store

logger = logging.getLogger(__name__)

# Directory containing the shell scripts — always the same package directory
# as this module, regardless of where the process was launched from.
_SCRIPTS_DIR = Path(__file__).parent

# Type alias for the subprocess.run-compatible callable
Runner = Callable[..., subprocess.CompletedProcess]

# Every ssh fails instead of asking for a password nobody types, and gives up
# connecting after this many seconds: a host that is off must not hold the
# backup until the system's TCP timeout. The step scripts use the same.
SSH_CONNECT_TIMEOUT = 10
SSH_OPTIONS = ("-o", "BatchMode=yes", "-o", f"ConnectTimeout={SSH_CONNECT_TIMEOUT}")

# How much of the before_backup command's output goes into its log, per
# stream: the end of it, where the error usually is. A command that writes a
# dump to stdout instead of to a file must not fill the log, or the report
# email that attaches it.
_BEFORE_OUTPUT_LIMIT = 20_000

# How long a before_backup command may take to end when the run is stopped,
# before it is ended by force
_BEFORE_STOP_SECONDS = 10

# How much of what a command said goes into the reason that a step failed: one
# line, but a path in it can be long
_REASON_LIMIT = 500

# The exit code of backup.sh when the source has no files while the newest
# snapshot has them
EMPTY_SOURCE = 3


@dataclass(frozen=True)
class _Before:
    """One command that runs before the backup copies."""

    command: str
    #: Written from dump settings, so it holds no password and is logged
    written: bool
    #: Which one of a list it is, for the log and the history; None without a list
    name: str | None


def _all_before(task: dict) -> list[_Before]:
    """What a task's ``before_backup`` runs, in order."""
    in_list = isinstance(task.get("before_backup"), list)
    found = []
    for number, one in enumerate(each_before(task), 1):
        before = one["before_backup"]
        if not before:
            continue
        written = is_dump_settings(before)
        found.append(_Before(
            command=dump_command(one) if written else before, written=written,
            name=f"{before_name(number)} ({dump_name(before)})" if in_list
            else None))
    return found


def task_excludes(task: dict, stores: Iterable[str]) -> list[str]:
    """What the backup of a task with valid dump settings leaves out: its ``excludes``, the
    *stores* that lie in its source, and the SQLite files it makes a copy of."""
    excludes = list(exclude_list(task.get("excludes")))
    by_itself = store_excludes(task["dir_source"], list(stores))
    for one in each_before(task):
        if is_dump_settings(one["before_backup"]):
            by_itself += dump_excludes(one)
    return excludes + [e for e in dict.fromkeys(by_itself) if e not in excludes]


class BackupTask:
    """Execute a configured backup task and record detailed step status.

    This class wraps the shell scripts that perform backups, retention,
    and remote sync, tracks their outcomes, and exposes a structured
    status dictionary for reporting and logging.
    """

    def __init__(
        self,
        task: dict,
        dir_local: str,
        dir_remote: str,
        work_dir: Path = None,
        runner: Runner = subprocess.run,
        ssh_config_file: Path = None,
        progress_file: Path = None,
        on_change: Callable[[dict], None] | None = None,
        bandwidth_limit: str | None = None,
        stop: StopSignal | None = None,
        log_db: LogDB | None = None,
        policy: Policy | None = None,
    ) -> None:
        """Construct a BackupTask from a task definition and backup locations.

        This stores the source and destination directories, initialises the
        status structure, configures the command runner, and writes out any
        configured exclude patterns.

        Args:
            task (dict): The task configuration dictionary containing at least
                ``name`` and ``dir_source``.
            dir_local (str): Local directory where backups for this task are stored.
            dir_remote (str): Remote directory (or host:dir spec) where backups are synced.
            work_dir (Path | None): Directory used for the excludes.lst file and step log files.
                Defaults to the current working directory.  Shell scripts are always
                resolved from the package directory (``_SCRIPTS_DIR``) regardless of
                this value.
            runner (Runner): Callable used to execute shell commands, mainly for testing injection.
            ssh_config_file (Path | None): Path to an SSH client config file passed via ``-F``.
                When set, all SSH connections use this config, which ensures the persisted
                known_hosts and IdentityFile entries from the data volume are used.
            progress_file (Path | None): File the sync script writes its progress
                to, passed in ``MNEMOSYNCE_PROGRESS_FILE``; the web app reads it
                for the progress bars.
            on_change (Callable | None): Called with the status when the run
                starts, and as each step starts and ends, with ``step`` the step
                it is on (None between steps) and ``lock_path`` the task's lock
                file. The caller writes the run down with it, so a run that is
                interrupted is not lost.
            bandwidth_limit (str | None): The most the sync to the remote store
                may send per second, as rsync's ``--bwlimit`` takes it, such as
                ``5M``; passed in ``MNEMOSYNCE_SYNC_BWLIMIT``. None for no limit.
            stop (StopSignal | None): Ends the run when it is asked to stop:
                the step it is on is ended (the retention finishes first), and
                the steps after it do not run. The status then has ``stopped``,
                and is not a success. None for a run that cannot be stopped.
            log_db (LogDB | None): Knows the stores that were used before: the
                sync does not run when the remote store is not the one it was
                (see ``store_marker``). None to sync without looking. It also
                knows whether a source without files was accepted. The caller
                looks at the local store, before it makes the task's folder
                there, and calls ``refuse`` instead of ``start``.
            policy (Policy | None): Which snapshots the retention keeps. None for the defaults.

        The task's optional ``before_backup`` is a shell command that runs at
        the start of the backup step, on the machine of the source: over SSH
        for a ``user@host:/path`` source, in a local shell otherwise. It is
        for making a consistent copy of data that changes while it is copied,
        such as a database dump. When it fails or runs longer than
        ``before_backup_timeout`` seconds, the backup step fails without
        copying anything. A list runs one after the other within that time,
        up to the first that fails.
        """
        self._name = task["name"]
        self._dir_source = task["dir_source"]
        self._dir_local = dir_local
        self._dir_remote = dir_remote
        self._status = {"name": self._name, "steps": []}
        self._scripts_dir = _SCRIPTS_DIR
        self._work_dir = work_dir or Path.cwd()
        self._runner = runner
        self._ssh_config_file = ssh_config_file
        self._progress_file = progress_file
        self._on_change = on_change
        self._bandwidth_limit = bandwidth_limit
        self._stop = stop
        self._log_db = log_db
        self._policy = policy or Policy()
        # Why the last remote location could not be reached, for the history
        self._unreachable: str | None = None
        # Dump settings: the command is written from them, holds no password,
        # and so is logged; an SQLite file in the source is left out
        self._before_backup = _all_before(task)
        self._dumps: list[str] = []
        self._accept_empty = False
        for one in each_before(task):
            if is_dump_settings(one["before_backup"]):
                self._dumps.append(posixpath.relpath(dump_path(one), source_dir(self._dir_source)))
        self._before_backup_timeout = task.get(
            "before_backup_timeout", DEFAULT_BEFORE_BACKUP_TIMEOUT
        )
        self._write_excludes(task_excludes(task, [dir_local, dir_remote]))

    def _write_excludes(self, excludes: list) -> None:
        """Write the task's rsync exclude patterns to the excludes list file.

        This recreates the excludes.lst file in the working directory so
        the backup scripts can skip any paths configured to be excluded.

        Args:
            excludes (list): A list of glob-style patterns to exclude from backup.
        """
        file_excludes = self._work_dir / "excludes.lst"
        if file_excludes.exists():
            file_excludes.unlink(missing_ok=True)
        file_excludes.write_text("\n".join(excludes), encoding="utf-8")

    def start(self) -> dict:
        """Run the full backup workflow for this task and return its status.

        This records the start and end times, executes each backup step in
        sequence, and reports whether the overall task completed successfully.
        An error that no step expects ends this task only: see ``ended_by_error``.

        Returns:
            dict: A status dictionary describing the task run, including step details and timing.
        """
        self._status["dt_task_start"] = time.time()
        try:
            return self._start()
        except Exception as exc:
            return ended_by_error(self._status, exc)

    def _start(self) -> dict:
        """Run the steps while holding the task's lock, which another run of
        the task may have."""
        with self._task_lock() as locked:
            if not locked:
                reason = f"Another run of task '{self._name}' is in progress"
                logger.error(reason)
                self._status["success"] = False
                self._status["dt_task_end"] = time.time()
                for step in ("backup", "retention", "sync", SPACE_STEP):
                    self._skip_step(step, reason=reason)
                return self._status
            self._status["step"] = None
            self._changed()
            return self._run_steps()

    def refuse(self, reason: str) -> dict:
        """The status of a run that did not start, with *reason* at its first
        step. Nothing is read or written."""
        self._status["dt_task_start"] = time.time()
        logger.error(reason)
        return self._not_started(reason)

    def _not_started(self, reason: str) -> dict:
        """End the run before its first step: recorded as steps that did not
        run, so the failure appears in the run history."""
        self._status["success"] = False
        self._status["dt_task_end"] = time.time()
        self._skip_step("backup", reason)
        self._skip_step("retention")
        self._skip_step("sync")
        self._skip_step(SPACE_STEP, NO_SNAPSHOT)
        return self._status

    def _changed(self) -> None:
        """Pass the status on to ``on_change``. Writing it down must not stop the
        backup: a failure is logged and the run goes on."""
        if self._on_change is None:
            return
        try:
            self._on_change(self._status)
        except Exception:
            logger.warning("Could not write down the progress of task '%s'", self._name,
                           exc_info=True)

    def _lock_path(self) -> Path:
        """The lock file of this task: see ``_task_lock``."""
        return task_lock_path(self._work_dir)

    @contextlib.contextmanager
    def _task_lock(self) -> Iterator[bool]:
        """Hold a lock on this task for the whole run, without waiting.

        Backup, retention and sync all change the task's folders, locally and
        on the remote. The web app runs one backup at a time, but a run from
        the command line is another process: this file lock keeps two runs of
        the same task from overlapping. A restore of the task holds it too.

        Yields:
            True when this run holds the lock, False when another run has it.
        """
        lock_path = self._lock_path()
        self._status["lock_path"] = str(lock_path)
        with hold_task_lock(self._work_dir) as locked:
            yield locked

    def _run_steps(self) -> dict:
        """Run backup, retention and sync in order; the caller holds the task lock. On the day
        of a pinned snapshot no backup is made, so its source need not be there."""
        try:
            pinned = self._pinned_today()
        except pins.PinsError as exc:
            return self._not_started(str(exc))
        if not pinned and not self._test_locations_local() and not self._asked_to_stop():
            return self._not_started(
                self._unreachable
                or f"Source or local destination not reachable "
                   f"(source: {self._dir_source}, dest: {self._dir_local})"
            )

        success = True
        for step_name, run in (
            ("backup", self._leave_pinned if pinned else self._backup),
            ("retention", self._apply_retention_policy),
            ("sync", self._reach_and_sync_remote),
        ):
            if success and self._asked_to_stop():
                self._status["stopped"] = True
                success = False
            if success:
                success = run()
            elif self._status.get("stopped"):
                self._skip_step(step_name, NOT_RUN_STEP)
            else:
                self._skip_step(step_name)

        # Whether the task succeeded is settled: counting the space does not
        # change it, and only follows a backup that made a snapshot
        self._status["success"] = success
        if self._status.get("stopped"):
            self._skip_step(SPACE_STEP, NOT_RUN_STEP)
        elif self._status["steps"][0].get("success"):
            self._count_space()
        else:
            self._skip_step(SPACE_STEP, NO_SNAPSHOT)
        self._status["dt_task_end"] = time.time()
        return self._status

    def _asked_to_stop(self) -> bool:
        """Whether this run was asked to stop."""
        return self._stop is not None and self._stop.asked

    def _run_command(
        self, cmd: list, kill_after: float | None = None, **kwargs
    ) -> subprocess.CompletedProcess:
        """Run a command that ends when the run is asked to stop. *kwargs* are
        those of ``subprocess.run``; for *kill_after* see ``StopSignal.run``.
        Output that is not in the encoding of this machine does not matter: what
        cannot be read of it becomes a replacement character."""
        if kwargs.get("text"):
            kwargs["errors"] = "replace"
        if self._stop is None:
            return self._runner(cmd, **kwargs)
        return self._stop.run(cmd, kill_after=kill_after, **kwargs)

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------

    def _pinned_today(self) -> bool:
        """Whether the snapshot of today is there and pinned; a new backup would replace it.
        A pin whose snapshot was removed by hand goes, as it is not for the next one.

        Raises:
            pins.PinsError: When there is one of today, and nobody can say if it is pinned.
                Without one the backup is made, and the retention then says what is wrong.
        """
        task_dir = Path(self._ensure_dir_path(self._dir_local)) / self._name
        today = task_dir / date.today().isoformat()
        try:
            pins.forget_removed(task_dir)
            return today.is_dir() and today.name in pins.read(task_dir)
        except pins.PinsError:
            if today.is_dir():
                raise
        except OSError:
            logger.warning("Cannot write which snapshots of '%s' are pinned", self._name,
                           exc_info=True)
        return False

    def _leave_pinned(self) -> bool:
        """The backup step on the day of a pinned snapshot: nothing runs, and that is no
        failure. The steps after it go on."""
        self._skip_step("backup", pins.PINNED_TODAY, success=True)
        return True

    def _backup(self) -> bool:
        """Run the main backup step for this task and return whether it succeeded.

        This invokes the backup shell script with the configured source and
        local destination directories and records the step outcome in status.
        A source without files, while the newest snapshot has them, fails: its
        drive may not be mounted. It is backed up once it is accepted on the
        dashboard (``LogDB.accept_source``).

        Returns:
            bool: True if the backup script completed successfully, otherwise False.
        """
        script = self._scripts_dir / "backup.sh"
        dir_local = self._ensure_dir_path(self._dir_local)

        if self._log_db is not None:
            known = self._log_db.empty_source(self._name, self._dir_source)
            self._accept_empty = known["accepted"]
        log_file = self._step_log_path("_backup.log")
        cmd = [str(script), self._name, dir_local, self._dir_source, str(log_file)]
        success = self._run_step(
            step_name="backup",
            cmd=cmd,
            log_suffix="_backup.log",
            dir_from=self._dir_source,
            dir_to=self._dir_local,
            before=self._run_before_backup if self._before_backup else None,
            why_failed=self._why_no_backup,
        )
        if success and self._log_db is not None:
            self._log_db.source_backed_up(self._name)
        return success

    def _why_no_backup(self, result: subprocess.CompletedProcess) -> str | None:
        """Why ``backup.sh`` made no snapshot, when its exit code says so."""
        if result.returncode != EMPTY_SOURCE:
            return None
        if self._log_db is not None:
            self._log_db.miss_source(self._name, self._dir_source)
        return (f"The source {self._dir_source} has no files, while the newest snapshot has, so "
                "its drive may not be mounted. No snapshot was made; the snapshots stay as they "
                "are. Mount the drive and run the backup again. If you emptied the source "
                "yourself, accept it on the dashboard.")

    def _run_before_backup(self) -> tuple[str | None, Path]:
        """Run the task's ``before_backup`` on the source's machine: its command, or
        each of a list in turn, up to the first that fails.

        A command's exit status, and the end of its output, go into
        ``<task>_before_backup.log`` in the working directory. A command
        written by hand is not written there or to the log: it may hold a
        password, and the report email attaches the log when the step fails.
        A command written from dump settings holds none, and is.

        Returns:
            A pair: why a command failed, or None when all succeeded, and the
            path of their log.
        """
        log_path = self._prepare_step_log("_before_backup.log")
        ends = time.monotonic() + self._before_backup_timeout
        log = []
        for number, before in enumerate(self._before_backup):
            # What the ones before it left of the time for all
            left = max(ends - time.monotonic(), 0.001) if number else self._before_backup_timeout
            if number and self._asked_to_stop():
                return STOPPED_STEP, log_path
            failed, said = self._run_one_before(before, left)
            log.append(said)
            try:
                log_path.write_text("\n\n".join(log), encoding="utf-8")
            except OSError:
                logger.warning("Cannot write %s", log_path, exc_info=True)
            if failed:
                return failed, log_path
        return None, log_path

    def _run_one_before(self, before: _Before, timeout: float) -> tuple[str | None, str]:
        """Run one command of ``before_backup``: why it failed, or None when it
        succeeded, and what the log says about it."""
        if there := remote(self._dir_source):
            where = there.host
            cmd = self._ssh_cmd(there.login, before.command)
        else:
            where = "this machine"
            cmd = ["sh", "-c", before.command]
        called = before.name or "the before_backup command"
        logger.info("Task '%s': running %s on %s", self._name, called, where)
        if before.written:
            logger.info("Task '%s': %s", self._name, before.command)

        stdout = stderr = ""
        try:
            result = self._run_command(
                cmd,
                kill_after=_BEFORE_STOP_SECONDS,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self._script_env(),
            )
            success = result.returncode == 0
            outcome = f"exit code {result.returncode}"
            stdout, stderr = result.stdout or "", result.stderr or ""
        except subprocess.TimeoutExpired as exc:
            success = False
            limit = f"{self._before_backup_timeout} s"
            outcome = (f"timed out after {limit}" if before.name is None
                       else f"timed out: all of before_backup may take {limit} together")
            stdout, stderr = _text(exc.stdout), _text(exc.stderr)
        except (subprocess.SubprocessError, OSError) as exc:
            success = False
            outcome = f"could not be started: {exc}"

        stopped = not success and self._asked_to_stop()
        if stopped:
            outcome = "ended, as the run was stopped"
            if there:
                outcome += f"; it may still finish on {where}"
        said = self._before_log(before, where, outcome, stdout, stderr)
        if success:
            logger.info("Task '%s': %s succeeded", self._name, called)
        elif stopped:
            logger.info("Task '%s': %s was %s", self._name, called, outcome)
        else:
            logger.error("Task '%s': %s on %s failed (%s); nothing is backed up",
                         self._name, called, where, outcome)
            if tail := stderr.strip()[-2000:]:
                logger.error(tail)
            error = _last_line(stderr) if outcome.startswith("exit code") else ""
            begin = before.name or "The before_backup command"
            return f"{begin} on {where} failed: {error or outcome}", said
        return (None if success else STOPPED_STEP), said

    def _before_log(
        self, before: _Before, where: str, outcome: str, stdout: str, stderr: str
    ) -> str:
        """What the log says of a before_backup command: its outcome and the end of its output."""
        return "\n".join([
            f"{before.name or 'before_backup'} of task '{self._name}' on {where}: {outcome}",
            *([f"command: {before.command}"] if before.written else []),
            "",
            "--- stderr (end) ---",
            stderr[-_BEFORE_OUTPUT_LIMIT:],
            "--- stdout (end) ---",
            stdout[-_BEFORE_OUTPUT_LIMIT:],
        ])

    def _apply_retention_policy(self) -> bool:
        """Apply the task's retention policy to its local backups.

        This invokes the retention shell script to remove older backup
        snapshots according to policy and records the step outcome in status.

        Returns:
            bool: True if the retention script completed successfully, otherwise False.
        """
        task_dir = Path(self._dir_local) / self._name
        names = [p.name for p in task_dir.iterdir()] if task_dir.is_dir() else []
        reason = doubtful_dates(names, last_left(task_dir))
        try:
            pins.read(task_dir)
        except pins.PinsError as exc:
            reason = str(exc)
        if reason:
            logger.error(f"Task '{self._name}': {reason}")
            self._skip_step("retention", reason=reason)
            return False
        script = self._scripts_dir / "delete_old_backups.sh"
        log_file = self._step_log_path("_remove_old.log")
        cmd = [str(script), self._name, self._dir_local, str(log_file), *self._policy.as_args()]
        logger.info(f"Running command: {' '.join(cmd)}")
        succeeded = self._run_step(
            step_name="retention",
            cmd=cmd,
            log_suffix="_remove_old.log",
            dir_from=self._dir_local,
            # It is short: it finishes, and no snapshot is left half removed
            stoppable=False,
        )
        if succeeded:
            try:
                remember(task_dir)
            except OSError as exc:
                logger.warning(f"Could not write down which snapshots were kept: {exc}")
        return succeeded

    def _reach_and_sync_remote(self) -> bool:
        """The sync step, when the remote store can be reached; otherwise the
        step is recorded as not run, with the reason."""
        if self._test_location_remote():
            return self._sync_remote()
        if self._asked_to_stop():
            self._status["stopped"] = True
            reason = NOT_RUN_STEP
        else:
            reason = (self._unreachable
                      or f"Remote destination not reachable: {self._dir_remote}")
        self._skip_step("sync", reason=reason)
        return False

    def _sync_remote(self) -> bool:
        """Synchronise this task's local backups to the remote destination.

        This invokes the remote sync shell script with the configured local
        and remote directories and records the step outcome in status.

        Returns:
            bool: True if the sync script completed successfully, otherwise False.
        """
        script = self._scripts_dir / "sync_backup_to_remote.sh"
        dir_local = self._ensure_dir_path(self._dir_local)
        dir_remote = self._ensure_dir_path(self._dir_remote)

        # Pass the log path _run_step records, so the report email finds the
        # script's log wherever the working directory is.
        log_file = self._step_log_path("_sync_remote.log")
        cmd = [str(script), self._name, dir_local, dir_remote, str(log_file)]
        logger.info(f"Running command: {' '.join(cmd)}")
        return self._run_step(
            step_name="sync",
            cmd=cmd,
            log_suffix="_sync_remote.log",
            dir_from=dir_local,
            dir_to=dir_remote,
        )

    def _count_space(self) -> None:
        """Count the space the task's snapshots take (``space.count_task``),
        as the step ``space``, into ``status["space"]``, with the large files
        that keep changing (``large_files.Changes``) in its ``changing``.

        The step fails when the task folder cannot be read; the task does
        not, as its backup is done. The error goes into the step's log. A run
        that is asked to stop by now is still the run it was: only the count
        is recorded as stopped.
        """
        step_name = SPACE_STEP
        if self._asked_to_stop():
            self._skip_step(step_name, STOPPED_SPACE)
            return
        task_dir = Path(self._ensure_dir_path(self._dir_local)) / self._name
        file_log = self._prepare_step_log("_space.log")
        self._begin_step(step_name)
        stopped, reason = False, None
        try:
            changes = Changes(task_dir)
            space = count_task(task_dir, check=self._stop.check if self._stop else None,
                               on_file=changes.see)
            changing = changes.found([snapshot.name for snapshot in space.snapshots])
            self._status["space"] = {**space.as_dict(), "changing": list(map(asdict, changing))}
            success = True
            logger.info(
                "Task '%s' takes %d bytes in %d snapshots, %d bytes as full copies",
                self._name, space.used, len(space.snapshots), space.full_copies,
            )
            if self._status["steps"] and self._step_succeeded("sync"):
                remote = self._count_remote()
                self._status["space_remote"] = remote
                for error in remote["errors"]:
                    logger.warning("Task '%s' on the remote store: %s", self._name, error)
        except Stopped:
            success, stopped, reason = False, True, STOPPED_SPACE
        except OSError as exc:
            success = False
            reason = f"Could not count the space of {task_dir}: {exc}"
            logger.error(reason)
            try:
                file_log.write_text(reason + "\n", encoding="utf-8")
            except OSError:
                logger.warning("Cannot write %s", file_log, exc_info=True)
        self._log_step_result(step_name, success, None, stopped)
        self._end_step(str(task_dir), None, success, file_log, reason)

    def _step_succeeded(self, step_name: str) -> bool:
        """Whether the step of this run with *step_name* ran and succeeded."""
        return any(s["step"] == step_name and s.get("success") for s in self._status["steps"])

    def _count_remote(self) -> dict:
        """Count the space of the task's folder on the remote store, after a
        sync that succeeded: over SSH with ``space.REMOTE_SCRIPT`` and the
        tools there, or with ``count_task`` for a store that is a local path.

        Returns:
            The figures as ``space.parse_remote`` gives them: None for what
            could not be counted, with the reasons in ``errors``. What it
            cannot count raises nothing: the backup is done.

        Raises:
            Stopped: The run was asked to stop.
        """
        now = time.time()
        if there := remote(self._dir_remote):
            host = there.host
            task_dir = f"{there.path.rstrip('/')}/{self._name}"
            cmd = self._ssh_cmd(there.login, f"sh -s -- {shlex.quote(task_dir)}")
            try:
                result = self._run_command(
                    cmd, input=REMOTE_SCRIPT, capture_output=True, text=True
                )
            except (subprocess.SubprocessError, OSError) as exc:
                space = parse_remote("", now)
                space["errors"].append(f"Could not count the space on {host}: {exc}")
                return space
            if self._stop and result.returncode != 0:
                self._stop.check()
            space = parse_remote(_text(result.stdout), now)
            if result.returncode != 0:
                reason = (_text(result.stderr).strip().splitlines() or
                          [f"exit code {result.returncode}"])[-1]
                space["errors"].append(f"Could not count the space on {host}: {reason}")
            return space
        task_dir = Path(self._dir_remote) / self._name
        try:
            space = count_task(
                task_dir, check=self._stop.check if self._stop else None
            ).as_dict()
            space["errors"] = []
        except OSError as exc:
            space = parse_remote("", now)
            space["errors"].append(f"Could not count the space of {task_dir}: {exc}")
        return space

    def _run_step(
        self,
        step_name: str,
        cmd: list,
        log_suffix: str,
        dir_from: str,
        dir_to: str = None,
        before: Callable[[], tuple[str | None, Path]] | None = None,
        stoppable: bool = True,
        why_failed: Callable[[subprocess.CompletedProcess], str | None] | None = None,
    ) -> bool:
        """Execute a single backup step command and record its result.

        This runs the given shell command, logs any errors, and appends a
        structured step record to the task status, with the reason when it
        failed.

        Args:
            step_name (str): Logical name of the step, such as ``"backup"`` or ``"sync"``.
            cmd (list): The command and arguments to execute via the runner.
            log_suffix (str): Suffix used to name the step-specific log file.
            dir_from (str): Source directory associated with this step.
            dir_to (str | None): Optional destination directory associated with this step.
            before (Callable | None): Runs first, as part of the step: when it
                gives a reason that it failed, *cmd* does not run, and the step
                fails with that reason and the log it returns.
            stoppable (bool): Whether *cmd* is ended when the run is asked to
                stop; otherwise it finishes first.
            why_failed (Callable | None): Gives the reason that *cmd* failed,
                or None when it knows none: then it is what the command said
                (``what_went_wrong``).

        Returns:
            bool: True if the step completed successfully, otherwise False.
        """
        file_log = self._prepare_step_log(log_suffix)

        self._begin_step(step_name)
        reason, before_log = before() if before else (None, None)
        if reason is None:
            success, result = self._execute_step_command(cmd, stoppable)
        else:
            success, result, file_log = False, None, before_log
        stopped = stoppable and not success and self._asked_to_stop()
        if stopped:
            self._status["stopped"] = True
            reason = STOPPED_STEP
        self._log_step_result(step_name, success, result, stopped)
        if result and not success and not stopped:
            if reason := why_failed(result) if why_failed else None:
                logger.error(reason)
            else:
                reason = f"The step failed: {what_went_wrong(result)}"

        self._end_step(self._ensure_dir_path(dir_from),
                       self._ensure_dir_path(dir_to) if dir_to else None,
                       success, file_log, reason)
        return success

    def _begin_step(self, step_name: str) -> None:
        """Say that a step started: it is the one the run is on, until ``_end_step``."""
        self._event(f"Task '{self._name}' step '{step_name}' started", "step_start", step=step_name)
        self._status["step"] = {"step": step_name, "dt_start": time.time()}
        self._changed()

    def _end_step(self, dir_from: str, dir_to: str | None, success: bool, file_log: Path,
                  reason: str | None) -> None:
        """Record the step the run was on, with *reason* when it did not succeed."""
        step, now = self._status["step"], time.time()
        self._status["steps"].append({
            "step": step["step"],
            "dir_from": dir_from,
            "dir_to": dir_to,
            "success": success,
            "dt_start": step["dt_start"],
            "dt_end": now,
            "time_elapsed": time.strftime("%H:%M:%S", time.gmtime(now - step["dt_start"])),
            "file_log": file_log,
            **({"skip_reason": reason} if reason else {}),
        })
        self._status["step"] = None
        self._changed()

    def _prepare_step_log(self, log_suffix: str) -> Path:
        """Create or reset the log file path for a step and return it.

        This constructs the step-specific log filename in the working
        directory and ensures any previous file is removed before use.
        """
        file_log = self._step_log_path(log_suffix)
        if file_log.exists():
            file_log.unlink()
        return file_log

    def _step_log_path(self, log_suffix: str) -> Path:
        """Return the path of a step's log file in the working directory."""
        return self._work_dir / (self._name + log_suffix)

    def _execute_step_command(
        self, cmd: list, stoppable: bool = True
    ) -> tuple[bool, subprocess.CompletedProcess]:
        """Run the step command using the configured runner and determine success.

        This executes the command and returns whether its return code is 0,
        along with the CompletedProcess. One that could not be started has the
        reason as its stderr.
        """
        run = self._run_command if stoppable else self._runner
        try:
            result = run(cmd, capture_output=True, text=True, errors="replace",
                         env=self._script_env())
        except (subprocess.SubprocessError, OSError) as exc:
            # OSError: the script or bash cannot be started. The step fails
            # like any other, so it is recorded and reported as failed.
            return False, subprocess.CompletedProcess(cmd, 127, "", str(exc))
        return result.returncode == 0, result

    def _log_step_result(
        self,
        step_name: str,
        success: bool,
        result: subprocess.CompletedProcess | None,
        stopped: bool = False,
    ) -> None:
        """Log a human-readable summary of the step outcome and any stderr.

        This writes success or failure messages to the logger and, on
        failure, logs the stderr output if it is available.
        """
        if success:
            self._event(
                f"Task '{self._name}' step '{step_name}' succeeded",
                "step_end", step=step_name, success=True,
            )
            if result and (said := _last_line(_text(result.stderr))):
                logger.info("Task '%s' step '%s': %s", self._name, step_name, said)
        elif stopped:
            self._event(
                f"Task '{self._name}' step '{step_name}' stopped",
                "step_end", step=step_name, success=False, stopped=True,
            )
        else:
            self._event(
                f"Task '{self._name}' step '{step_name}' failed",
                "step_end", step=step_name, success=False, level=logging.ERROR,
            )
            if result and result.stderr:
                logger.error(result.stderr)

    # ------------------------------------------------------------------
    # Location checks
    # ------------------------------------------------------------------

    def _test_locations_local(self) -> bool:
        """Verify that both the source and local backup locations are reachable.

        This checks that the source directory exists and that the local
        destination is available before attempting any backup work.

        Returns:
            bool: True if both locations are reachable, otherwise False.
        """
        source_ok = self._test_location(self._dir_source, create_if_missing=False)
        if not source_ok and not self._asked_to_stop():
            logger.error(f"Cannot reach back-up source '{self._dir_source}'")
        dest_ok = self._test_location(self._dir_local, create_if_missing=True)
        if not dest_ok and not self._asked_to_stop():
            logger.error(f"Cannot reach back-up local destination '{self._dir_local}'")
        return source_ok and dest_ok

    def _test_location_remote(self) -> bool:
        reachable = self._test_location(
            self._dir_remote, create_if_missing=True, before=self._open_remote_store
        )
        if not reachable and not self._asked_to_stop():
            logger.error(f"Cannot reach back-up remote destination '{self._dir_remote}'")
        return reachable

    def _open_remote_store(self) -> bool:
        """Whether the remote store is the one used before (``store_marker``)."""
        if self._log_db is None:
            return True
        there = remote(self._dir_remote)

        def shell(script: str) -> subprocess.CompletedProcess:
            if there:
                cmd = self._ssh_cmd(there.login, f"sh -s -- {shlex.quote(there.path)}")
            else:
                cmd = ["sh", "-s", "--", self._dir_remote]
            return self._run_command(cmd, input=script, capture_output=True, text=True)

        reason = open_store(self._log_db, REMOTE, self._dir_remote, shell)
        if reason and not self._asked_to_stop():
            self._unreachable = reason
            logger.error(reason)
        return reason is None

    def _test_location(self, dir_location: str, create_if_missing: bool = False,
                       before: Callable[[], bool] | None = None) -> bool:
        """Check that the configured remote backup destination is reachable.

        This verifies that the remote host, SSH access, and destination
        directory are available before attempting to sync backups. *before*
        runs once the host is reached and before a folder is made there; when
        it says no, the location counts as not reachable.

        Returns:
            bool: True if the remote destination is reachable, otherwise False.
        """
        if reason := why_not_used(dir_location):
            self._unreachable = reason
            logger.error(reason)
            return False
        if there := remote(dir_location):
            return self._host_reachable(
                host=there.host,
                user=there.user,
                dir=there.path,
                create_if_missing=create_if_missing,
                before=before,
            )
        if before and not before():
            return False
        path = Path(dir_location)
        if not path.exists():
            if create_if_missing:
                try:
                    logger.warning(f"Local directory '{path}' does not exist, creating it")
                    path.mkdir(parents=True, exist_ok=True)
                except PermissionError:
                    logger.error(f"Permission denied creating directory '{path}'")
                    return False
            else:
                logger.error(f"Local directory '{path}' does not exist")
                return False

        return path.is_dir()

    def _host_reachable(self, host: str, user: str, dir: str, create_if_missing: bool,
                        before: Callable[[], bool] | None = None) -> bool:
        """Check that a remote host, SSH access, and directory are all reachable.

        SSH decides: a host that does not answer ping, such as Windows with its
        default firewall, is backed up when SSH works. Only when SSH fails is
        the host pinged, so the error says whether it is off or only refuses
        SSH.

        Args:
            host (str): Hostname or IP address of the remote machine.
            user (str): Username to use when connecting via SSH.
            dir (str): Absolute path to the expected backup directory on the remote host.
            create_if_missing (bool): Make the directory when it is not there.
            before (Callable | None): See ``_test_location``.

        Returns:
            bool: True if all connectivity and directory checks succeed, otherwise False.
        """
        login = self._run_command(
            self._ssh_cmd(f"{user}@{host}", "exit"), capture_output=True, text=True
        )
        if login.returncode != 0 and self._asked_to_stop():
            return False
        if login.returncode != 0:
            self._unreachable = self._unreachable_message(host, user, _text(login.stderr))
            logger.error(self._unreachable)
            return False
        if before and not before():
            return False
        if (
            self._run_command(
                self._ssh_cmd(f"{user}@{host}", f"test -d {shlex.quote(dir)}"), capture_output=True
            ).returncode
            != 0
        ):
            if self._asked_to_stop():
                return False
            if create_if_missing:
                logger.warning(f"Directory '{dir}' not found on '{host}', creating it")
                mkdir_result = self._run_command(
                    self._ssh_cmd(f"{user}@{host}", f"mkdir -p {shlex.quote(dir)}"),
                    capture_output=True,
                    text=True,
                )
                if mkdir_result.returncode != 0:
                    logger.error(
                        f"Failed to create directory '{dir}' on '{host}': {mkdir_result.stderr}"
                    )
                    return False
            else:
                return False

        return True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _unreachable_message(self, host: str, user: str, ssh_error: str) -> str:
        """Why SSH to *host* failed: the host is off or not on the network (no
        answer to ping either), or it is there and refuses SSH."""
        ping = self._run_command(["ping", "-c", "1", "-W", "3", host], capture_output=True)
        detail = f": {ssh_error.strip()}" if ssh_error.strip() else ""
        if ping.returncode != 0:
            return (
                f"Cannot reach host '{host}': no answer to ping and no SSH connection "
                f"as '{user}'{detail}"
            )
        return f"Host '{host}' answers ping, but SSH as '{user}' failed{detail}"

    def _skip_step(self, step_name: str, reason: str = PREVIOUS_FAILED,
                   success: bool = False) -> None:
        """Record a step that did not run, with *reason*; *success* when it did not have to."""
        self._event(
            f"Task '{self._name}' step '{step_name}' skipped: {reason}",
            "step_skipped", step=step_name,
        )
        now = time.time()
        self._status["steps"].append({
            "step": step_name,
            "dir_from": self._dir_source,
            "dir_to": self._dir_local,
            "success": success,
            "dt_start": now,
            "dt_end": now,
            "time_elapsed": "00:00:00",
            "file_log": self._work_dir / f"{self._name}_{step_name}.log",
            "skipped": True,
            "skip_reason": reason,
        })

    def _script_env(self) -> dict | None:
        """Return the environment for the step scripts.

        The scripts connect with the SSH config the web UI manages. Its path
        follows DATA_ROOT, so it is passed in ``MNEMOSYNCE_SSH_CONFIG`` rather
        than left to the scripts' default of ``/data/ssh/ssh_config``.

        Returns:
            The environment with the variable set, or None (inherit as is) when
            no SSH config file or progress file is configured. With a progress
            file, ``MNEMOSYNCE_TASK`` names the task the progress belongs to.
            ``MNEMOSYNCE_SYNC_BWLIMIT`` holds the sync's bandwidth limit, if any,
            ``MNEMOSYNCE_DUMP`` where in the source the dumps of the task's dump
            settings are, a line each, and ``MNEMOSYNCE_EMPTY_SOURCE`` is ``accept`` when a
            source without files is backed up as it is.
        """
        extra = {}
        if self._ssh_config_file:
            extra["MNEMOSYNCE_SSH_CONFIG"] = str(self._ssh_config_file)
        if self._progress_file:
            extra["MNEMOSYNCE_PROGRESS_FILE"] = str(self._progress_file)
            extra["MNEMOSYNCE_TASK"] = self._name
        if self._bandwidth_limit:
            extra["MNEMOSYNCE_SYNC_BWLIMIT"] = self._bandwidth_limit
        if self._dumps:
            extra["MNEMOSYNCE_DUMP"] = "\n".join(self._dumps)
        if self._accept_empty:
            extra["MNEMOSYNCE_EMPTY_SOURCE"] = "accept"
        if not extra:
            return None
        return {**os.environ, **extra}

    def _event(self, message: str, event: str, level: int = logging.INFO, **fields) -> None:
        """Log *message* with a structured progress event attached.

        The event rides along in the record's ``progress`` attribute, so the web
        app's progress view can follow steps without matching log text.

        Args:
            message: The human-readable log line.
            event: The event name, such as ``step_start`` or ``step_end``.
            level: The log level.
            **fields: More event data, such as ``step`` and ``success``.
        """
        progress = {"event": event, "task": self._name, **fields}
        logger.log(level, message, extra={"progress": progress})

    def _ssh_cmd(self, *args: str) -> list:
        """Build an ssh command list: -F <config> when configured, then the
        options every ssh gets (BatchMode, ConnectTimeout), then *args*."""
        cmd = ["ssh"]
        if self._ssh_config_file:
            cmd += ["-F", str(self._ssh_config_file)]
        cmd += [*SSH_OPTIONS, *args]
        return cmd

    def _ensure_dir_path(self, path: str) -> str:
        """Ensure rsync treats path as a directory."""
        if not path:
            return path
        return path if path.endswith("/") else f"{path}/"


def _text(output: str | bytes | None) -> str:
    """Output captured from a process that timed out: bytes, text or nothing."""
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output


def ended_by_error(status: dict, exc: Exception) -> dict:
    """End the run of a task on an error that nothing expected, so it is stored
    and told as any failed run, and the tasks after it still run.

    Args:
        status: The status of the run so far: at least ``name`` and
            ``dt_task_start``, the ``steps`` that ended, and ``step``, the one
            it was on.

    Returns:
        *status*, with the error as the reason of the step it was on, or of the
        next one, and the steps after that as not run. A run that only had its
        space left to count keeps its own result.
    """
    logger.error("Task '%s' stopped on an unexpected error", status["name"], exc_info=exc)
    return _ended(status, f"The task stopped on an unexpected error: {type(exc).__name__}: {exc}")


def refused_task(name: str, dt_start: float, reason: str) -> dict:
    """The status of a task that does not run, as a setting of it cannot be used."""
    return _ended({"name": name, "dt_task_start": dt_start}, reason)


def _ended(status: dict, reason: str | None) -> dict:
    """Complete the *status* of a task that ended for *reason*, as ``ended_by_error`` says."""
    now = time.time()
    steps = status.setdefault("steps", [])
    done = {step["step"] for step in steps}
    current = status.get("step") or {}
    status["step"] = None
    started = current.get("dt_start") or max(
        [status["dt_task_start"], *(step["dt_end"] for step in steps)])
    for name in (*STEPS, SPACE_STEP):
        if name in done:
            continue
        failed = reason is not None and current.get("step") in (None, name)
        steps.append({
            "step": name, "success": False,
            "dt_start": started if failed else now, "dt_end": now,
            "time_elapsed": time.strftime("%H:%M:%S", time.gmtime(now - started if failed else 0)),
            "skip_reason": reason if failed else PREVIOUS_FAILED,
            **({} if failed else {"skipped": True}),
        })
        # For the progress view, as BackupTask._event does
        logger.log(
            logging.ERROR if failed else logging.INFO, "Task '%s' step '%s' %s",
            status["name"], name, "failed" if failed else f"skipped: {PREVIOUS_FAILED}",
            extra={"progress": {"event": "step_end" if failed else "step_skipped",
                                "task": status["name"], "step": name, "success": False}})
        if failed:
            reason = None
    if not set(STEPS) <= done:
        status["success"] = False
    status.setdefault("success", False)
    status["dt_task_end"] = now
    return status


def _last_line(output: str) -> str:
    """The last line of *output* that is not empty, or ""."""
    return (output.strip().splitlines() or [""])[-1].strip()


def what_went_wrong(result: subprocess.CompletedProcess) -> str:
    """The line of a failed step's stderr that says most: the first error of
    rsync or ssh itself, as those after it often follow from it. Not rsync's
    summary, and not that the connection closed: what was said before that
    tells why, such as a login that was refused."""
    lines = [line.strip() for line in _text(result.stderr).splitlines() if line.strip()]
    for line in lines:
        if line.startswith(("rsync: ", "ssh: ")) and "connection unexpectedly closed" not in line:
            return line[:_REASON_LIMIT]
    said = [line for line in lines if not line.startswith("rsync")]
    return (said or lines or [f"exit code {result.returncode}"])[-1][:_REASON_LIMIT]


def task_lock_path(work_dir: Path) -> Path:
    """The lock file of the task whose folder in the local store is *work_dir*.

    It is named after the task folder and lives in the temporary directory,
    not in the task folder, which the sync step copies to the remote.
    """
    key = hashlib.sha256(str(Path(work_dir).resolve()).encode()).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"mnemosynce-task-{key}.lock"


@contextlib.contextmanager
def hold_task_lock(work_dir: Path) -> Iterator[bool]:
    """Hold the lock of a task (``task_lock_path``) without waiting.

    Yields:
        True when the caller holds the lock, False when another run has it.
    """
    with open(task_lock_path(work_dir), "a") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)


def task_lock_held(lock_path: str | None) -> bool:
    """Whether a process holds the lock of a task run (see ``BackupTask._task_lock``).

    The lock is tried without waiting and given back at once. A lock held in
    this process by another open file counts as held, as one in another
    process does.

    Args:
        lock_path: The lock file a run wrote down, or None.

    Returns:
        True while a run holds it; False when nothing does, or the file is gone.
    """
    if not lock_path or not Path(lock_path).exists():
        return False
    with open(lock_path, "a") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(lock_file, fcntl.LOCK_UN)
        return False
