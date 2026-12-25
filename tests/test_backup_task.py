"""Tests for backup_task.py."""
import subprocess
from pathlib import Path

from backup_server.backup_task import BackupTask


def make_task(
    tmp_path: Path,
    src_dir: Path,
    dst_dir: Path,
    runner,
    remote: str = "user@host:/remote",
    excludes: list = None,
) -> BackupTask:
    return BackupTask(
        task={"name": "test-task", "dir_source": str(src_dir), "excludes": excludes or []},
        dir_local=str(dst_dir),
        dir_remote=remote,
        work_dir=tmp_path,
        runner=runner,
    )


# ---------------------------------------------------------------------------
# _write_excludes
# ---------------------------------------------------------------------------

def test_write_excludes_creates_file(work_dir, src_dir, dst_dir, fake_runner):
    make_task(work_dir, src_dir, dst_dir, fake_runner(), excludes=["tmp", ".cache"])
    excludes_file = work_dir / "excludes.lst"
    assert excludes_file.exists()
    assert excludes_file.read_text() == "tmp\n.cache"


def test_write_excludes_empty_list(work_dir, src_dir, dst_dir, fake_runner):
    make_task(work_dir, src_dir, dst_dir, fake_runner(), excludes=[])
    assert (work_dir / "excludes.lst").read_text() == ""


# ---------------------------------------------------------------------------
# _stderr_has_no_fatal_errors
# ---------------------------------------------------------------------------

def test_stderr_permission_denied_is_not_fatal(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    result = task._stderr_has_no_fatal_errors(
        "some context: Permission denied (13)"
    )
    assert result is True


def test_stderr_rsync_attrs_warning_is_not_fatal(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    result = task._stderr_has_no_fatal_errors(
        "rsync error: some files/attrs were not transferred (code 23)"
    )
    assert result is True


def test_stderr_unknown_error_is_fatal(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    assert task._stderr_has_no_fatal_errors("rsync: connection unexpectedly closed") is False


def test_stderr_empty_string_is_success(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    assert task._stderr_has_no_fatal_errors("") is True


# ---------------------------------------------------------------------------
# _test_location
# ---------------------------------------------------------------------------

def test_test_location_local_existing_dir(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    assert task._test_location(str(src_dir)) is True


def test_test_location_local_missing_dir(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    assert task._test_location("/nonexistent/path/xyz") is False


def _recording_runner(results: dict):
    """A runner that answers by the command (``ping``, ``exit``, ``test``,
    ``mkdir``) and records each command it ran."""
    calls = []

    def runner(cmd, **kwargs):
        calls.append(cmd)
        key = "ping" if cmd[0] == "ping" else cmd[-1].split()[0]
        returncode, stderr = results.get(key, (0, ""))
        return subprocess.CompletedProcess(cmd, returncode, stdout="", stderr=stderr)

    return runner, calls


def test_a_reachable_host_is_not_pinged(work_dir, src_dir, dst_dir):
    """SSH decides; a host that drops ping, such as Windows, costs no wait."""
    runner, calls = _recording_runner({"ping": (1, "")})
    task = make_task(work_dir, src_dir, dst_dir, runner)

    assert task._test_location("user@host:/some/dir") is True
    assert [c[0] for c in calls] == ["ssh", "ssh"]
    assert calls[0] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                        "user@host", "exit"]


def test_a_host_that_is_off_names_ping_and_ssh(work_dir, src_dir, dst_dir, caplog):
    runner, calls = _recording_runner({
        "exit": (255, "ssh: connect to host host port 22: Connection timed out\n"),
        "ping": (1, ""),
    })
    task = make_task(work_dir, src_dir, dst_dir, runner)

    assert task._test_location("user@host:/some/dir") is False
    assert calls[1] == ["ping", "-c", "1", "-W", "3", "host"]
    assert task._unreachable == (
        "Cannot reach host 'host': no answer to ping and no SSH connection as 'user': "
        "ssh: connect to host host port 22: Connection timed out"
    )
    assert task._unreachable in caplog.text


def test_a_host_that_refuses_ssh_says_it_answers_ping(work_dir, src_dir, dst_dir):
    runner, _ = _recording_runner({"exit": (255, "Permission denied (publickey).")})
    task = make_task(work_dir, src_dir, dst_dir, runner)

    assert task._test_location("user@host:/some/dir") is False
    assert task._unreachable == (
        "Host 'host' answers ping, but SSH as 'user' failed: Permission denied (publickey)."
    )


def test_test_location_remote_dir_missing(work_dir, src_dir, dst_dir):
    """Without create_if_missing a missing folder fails, and is not created."""
    runner, calls = _recording_runner({"test": (1, "")})
    task = make_task(work_dir, src_dir, dst_dir, runner)
    assert task._test_location("user@host:/some/dir") is False
    assert not any("mkdir" in c[-1] for c in calls)


def test_an_unreachable_remote_store_is_the_reason_the_sync_did_not_run(
    work_dir, src_dir, dst_dir
):
    runner, _ = _recording_runner({"exit": (255, ""), "ping": (1, "")})
    task = make_task(work_dir, src_dir, dst_dir, runner, remote="user@store:/backups")

    status = task.start()

    sync = next(s for s in status["steps"] if s["step"] == "sync")
    assert sync["skip_reason"] == (
        "Cannot reach host 'store': no answer to ping and no SSH connection as 'user'"
    )


def test_an_unreachable_source_is_the_reason_the_backup_did_not_run(tmp_path, dst_dir):
    runner, _ = _recording_runner({"exit": (255, ""), "ping": (0, "")})
    task = BackupTask(
        task={"name": "t", "dir_source": "user@pc:/home/user", "excludes": []},
        dir_local=str(dst_dir), dir_remote=str(dst_dir), work_dir=tmp_path, runner=runner,
    )

    status = task.start()

    assert status["steps"][0]["skip_reason"] == "Host 'pc' answers ping, but SSH as 'user' failed"


# ---------------------------------------------------------------------------
# _run_step
# ---------------------------------------------------------------------------

def test_run_step_success_appends_to_status(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner(returncode=0))
    result = task._run_step("backup", ["echo", "hi"], "_backup.log", str(src_dir), str(dst_dir))
    assert result is True
    assert len(task._status["steps"]) == 1
    step = task._status["steps"][0]
    assert step["step"] == "backup"
    assert step["success"] is True


def test_run_step_failure_appends_to_status(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner(returncode=1))
    result = task._run_step("backup", ["false"], "_backup.log", str(src_dir), str(dst_dir))
    assert result is False
    assert task._status["steps"][0]["success"] is False


def test_run_step_check_stderr_ignores_known_warnings(work_dir, src_dir, dst_dir, fake_runner):
    runner = fake_runner(returncode=1, stderr="some context: Permission denied (13)")
    task = make_task(work_dir, src_dir, dst_dir, runner)
    result = task._run_step(
        "backup", ["false"], "_backup.log", str(src_dir), str(dst_dir), check_stderr=True
    )
    # returncode was 1, but stderr only contains ignorable warnings → success
    assert result is True


def test_run_step_creates_log_file_entry(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    task._run_step("backup", ["echo"], "_backup.log", str(src_dir))
    assert task._status["steps"][0]["file_log"] == work_dir / "test-task_backup.log"


# ---------------------------------------------------------------------------
# start() — full pipeline
# ---------------------------------------------------------------------------

def test_start_full_success(work_dir, src_dir, dst_dir, fake_runner):
    # backup + retention + ssh-login + ssh-dir (the remote store) + sync
    # All succeed
    (dst_dir / "test-task").mkdir()  # what the backup made
    task = make_task(work_dir, src_dir, dst_dir, fake_runner(returncode=0))
    status = task.start()
    assert status["success"] is True
    step_names = [s["step"] for s in status["steps"]]
    assert step_names == ["backup", "retention", "sync", "space"]
    assert status["steps"][-1]["success"] is True
    assert status["space"]["snapshots"] == []


def test_start_stops_early_when_local_dirs_unreachable(work_dir, tmp_path, fake_runner):
    # Source dir does not exist → _test_locations_local returns False immediately
    task = BackupTask(
        task={"name": "t", "dir_source": str(tmp_path / "nonexistent"), "excludes": []},
        dir_local=str(tmp_path / "dst"),
        dir_remote="user@host:/remote",
        work_dir=work_dir,
        runner=fake_runner(),
    )
    status = task.start()
    assert status["success"] is False
    # All steps are recorded as skipped so the failure appears in run history
    assert all(not s["success"] for s in status["steps"])
    assert all(s.get("skipped") for s in status["steps"])
    assert [s["step"] for s in status["steps"]] == ["backup", "retention", "sync", "space"]


def test_start_stops_after_backup_failure(work_dir, src_dir, dst_dir, fake_runner_sequence):
    # Local dir checks pass (returncode=0), backup script fails (returncode=1)
    runner = fake_runner_sequence([(1, "fatal error")])  # backup fails
    task = make_task(work_dir, src_dir, dst_dir, runner)
    # Patch location checks to always pass so we reach _backup()
    task._test_locations_local = lambda: True
    status = task.start()
    assert status["success"] is False
    # The failed backup step plus the skipped steps are all recorded
    assert len(status["steps"]) == 4
    assert status["steps"][0]["step"] == "backup"
    assert status["steps"][0]["success"] is False
    assert not status["steps"][0].get("skipped")   # backup actually ran and failed
    assert status["steps"][1]["step"] == "retention"
    assert status["steps"][1].get("skipped")        # retention was skipped
    assert status["steps"][2]["step"] == "sync"
    assert status["steps"][2].get("skipped")        # sync was skipped
    assert status["steps"][3]["step"] == "space"
    assert status["steps"][3]["skip_reason"] == "No new snapshot to count"


# ---------------------------------------------------------------------------
# SSH config for the step scripts
# ---------------------------------------------------------------------------

def test_step_scripts_get_the_configured_ssh_config(work_dir, src_dir, dst_dir, tmp_path):
    """The scripts get the SSH config path from the app, not their /data default."""
    envs = []

    def runner(cmd, **kwargs):
        import subprocess
        envs.append(kwargs.get("env"))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    ssh_config = tmp_path / "elsewhere" / "ssh_config"
    task = BackupTask(
        task={"name": "test-task", "dir_source": str(src_dir), "excludes": []},
        dir_local=str(dst_dir),
        dir_remote="user@host:/remote",
        work_dir=work_dir,
        runner=runner,
        ssh_config_file=ssh_config,
    )
    task._backup()
    task._sync_remote()
    assert [e["MNEMOSYNCE_SSH_CONFIG"] for e in envs] == [str(ssh_config)] * 2
    assert envs[0]["PATH"]  # the rest of the environment is kept


def test_step_scripts_inherit_environment_without_ssh_config(work_dir, src_dir, dst_dir):
    envs = []

    def runner(cmd, **kwargs):
        import subprocess
        envs.append(kwargs.get("env"))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    task = make_task(work_dir, src_dir, dst_dir, runner)
    task._backup()
    assert envs == [None]


# ---------------------------------------------------------------------------
# One run per task, and the sync log path
# ---------------------------------------------------------------------------

def test_second_run_of_same_task_is_refused(work_dir, src_dir, dst_dir, fake_runner):
    """While one run holds a task, another run of it (say from the command line)
    stops at once and runs no step."""
    calls = []

    def runner(cmd, **kwargs):
        calls.append(cmd)
        return fake_runner()(cmd, **kwargs)

    first = make_task(work_dir, src_dir, dst_dir, runner)
    second = make_task(work_dir, src_dir, dst_dir, runner)
    with first._task_lock() as locked:
        assert locked
        status = second.start()

    assert calls == []
    assert status["success"] is False
    assert [s["step"] for s in status["steps"]] == ["backup", "retention", "sync", "space"]
    assert all("in progress" in s["skip_reason"] for s in status["steps"])


def test_task_lock_is_released_after_a_run(work_dir, src_dir, dst_dir, fake_runner):
    task = make_task(work_dir, src_dir, dst_dir, fake_runner())
    task.start()
    with task._task_lock() as locked:
        assert locked


def test_sync_script_gets_the_log_path_that_is_recorded(work_dir, src_dir, dst_dir):
    """The report email attaches the recorded log, so the script must write there."""
    cmds = []

    def runner(cmd, **kwargs):
        import subprocess
        cmds.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    task = make_task(work_dir, src_dir, dst_dir, runner)
    task._sync_remote()

    recorded = task._status["steps"][-1]["file_log"]
    assert cmds[0][-1] == str(recorded)
    assert Path(recorded).parent == work_dir


def test_a_clock_that_was_far_ahead_removes_nothing_in_either_store(work_dir, src_dir, dst_dir):
    """The retention and the sync, which removes what the retention did, do not run (#217)."""
    names = ["2026-12-23", "2026-12-24", "2035-01-01"]
    for name in names:
        (dst_dir / "test-task" / name).mkdir(parents=True)
    ran = []

    def runner(cmd, **kwargs):
        ran.append(Path(cmd[0]).name)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    status = make_task(work_dir, src_dir, dst_dir, runner).start()

    assert "backup.sh" in ran
    assert not {"delete_old_backups.sh", "sync_backup_to_remote.sh"} & set(ran)
    assert not status["success"]
    retention, sync = status["steps"][1:3]
    assert "2026-12-24 and 2035-01-01" in retention["skip_reason"]
    assert sync["skip_reason"] == "Previous step failed"
