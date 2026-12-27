"""What differs between the runs that ``web.runs`` does one after the other: checks of snapshots
and trials of a restore. Each is written down as it starts and as it ends, and told when it failed;
the run slot, stopping and the progress are the same for both, and in ``web.runs``.
"""

from abc import ABC, abstractmethod

from backup_server.backup_task import hold_task_lock
from backup_server.check import REMOTE, Check
from backup_server.database import LogDB
from backup_server.trial_report import about
from backup_server.trial_run import TrialRun
from web.run_state import state
from web.trials import tell_trials


class RunKind(ABC):
    """A kind of run that has one job or more."""

    #: The name of the run and of its one step, in ``web.run_state``
    name: str

    @abstractmethod
    def label(self, first) -> str:
        """What the progress view calls a run of one job; one of ``backup_server.messages``."""

    def job_name(self, job) -> str:
        """What a job is of, among the others of its run."""
        return job.task

    @abstractmethod
    def close_open(self, log_db: LogDB) -> int:
        """Store the ones that did not end as interrupted; returns how many there were."""

    @abstractmethod
    def start(self, log_db: LogDB, job) -> int:
        """Write a job down as it starts; returns its id."""

    @abstractmethod
    def do(self, job) -> dict:
        """Do a job, until it ended or was stopped. Returns its status."""

    @abstractmethod
    def end(self, log_db: LogDB, id_job: int, status: dict) -> None:
        """Write down how it ended."""

    @abstractmethod
    def tell(self, app, statuses: list[dict]) -> bool:
        """Tell at once about the ones that failed."""


class Checks(RunKind):
    """Checks of snapshots (``backup_server.check.Check``)."""

    name = "check"

    def label(self, first: Check) -> str:
        other = "the remote store" if first.against == REMOTE else "the source"
        return f"Check of {first.snapshot} of {first.task} against {other}"

    def close_open(self, log_db: LogDB) -> int:
        return log_db.close_open_checks()

    def start(self, log_db: LogDB, job: Check) -> int:
        return log_db.start_check(job.task, job.now(), job.snapshot, job.against, job.monthly)

    def do(self, job: Check) -> dict:
        job.on_progress = state.check_progress
        # A backup of the task from the command line does not run at the same time
        with hold_task_lock(job.task_dir) as locked:
            if locked:
                return job.run(on_count=lambda c: state.check_started(c.files, c.size))
            return job.refuse(f"A run of task '{job.task}' is going, from the command line: "
                              "nothing was checked. Try again when it has finished.")

    def end(self, log_db: LogDB, id_job: int, status: dict) -> None:
        log_db.end_check(id_job, status)

    def tell(self, app, statuses: list[dict]) -> bool:
        from web.monthly_check import tell_checks

        return tell_checks(app, statuses)


class Trials(RunKind):
    """Trials of a restore (``web.trials``). Each takes the lock of its task by itself."""

    name = "trial"

    def label(self, first: TrialRun) -> str:
        return f"Trial of a restore of {first.task}" if first.task else self.job_name(first)

    def job_name(self, job: TrialRun) -> str:
        return about({"task": job.task})

    def close_open(self, log_db: LogDB) -> int:
        return log_db.trials.close_open()

    def start(self, log_db: LogDB, job: TrialRun) -> int:
        return log_db.trials.start(job.task, job.now(), job.monthly)

    def do(self, job: TrialRun) -> dict:
        return job.run()

    def end(self, log_db: LogDB, id_job: int, status: dict) -> None:
        log_db.trials.end(id_job, status)

    def tell(self, app, statuses: list[dict]) -> bool:
        return tell_trials(app, statuses)


CHECKS, TRIALS = Checks(), Trials()
