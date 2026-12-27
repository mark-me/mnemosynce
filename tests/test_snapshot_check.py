"""Check a snapshot against the remote store or the source (#105).

- The check: what rsync's checksums find, sorted into faults and changes,
  against the remote store and against the source; a snapshot not sent yet;
  the snapshot never written; stopping; rsync failing.
- Storing checks, and the history.
- Running one in the web app: the Snapshots page, the run slot and the task's
  lock, the progress view and its Stop button, the result page.
- The monthly check: its hour, its snapshots, switched off.
- The emails: at once for a fault, and in the next report or summary.
"""

import hashlib
import os
import shutil
import subprocess
import threading
import time
from datetime import date, datetime, timedelta
from email import message_from_string
from pathlib import Path

import pytest
import yaml

from backup_server import check as checking
from backup_server.backup_task import hold_task_lock
from backup_server.check import (
    ADDED,
    CHANGED,
    DAMAGED,
    DIFFERENT,
    EXTRA,
    MISSING,
    REMOTE,
    REMOVED,
    SOURCE,
    Check,
    synced,
)
from backup_server.check_report import compose, describe_checks, needs_email, subject
from backup_server.config_file import monthly_check_errors
from backup_server.database import INTERRUPTED_CHECK, LogDB
from backup_server.email_report import EmailReport
from backup_server.retention import retention
from backup_server.weekly_summary import summarise
from web import checks, monthly_check, run_kinds, runs
from web.clock import server_zone
from web.dashboard_data import get_task_history
from web.run_state import state

SNAP = "2026-12-18"
OLDER = "2026-12-11"
OLD_TIME = 1_700_000_000
pytestmark = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


def _write(path: Path, text: str, mtime: float = OLD_TIME) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (mtime, mtime))
    return path


def _copy(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, symlinks=True, copy_function=shutil.copy2)


@pytest.fixture
def store(tmp_path):
    """A task with a snapshot in the local store, the same on the remote store
    and in the source, and listed as sent."""
    local, remote, source = tmp_path / "local", tmp_path / "remote", tmp_path / "source"
    task_dir = local / "docs"
    snap = task_dir / SNAP
    _write(snap / "letter.txt", "dear all")
    _write(snap / "photos" / "a.jpg", "a" * 1000)
    _write(snap / "photos" / "b.jpg", "b" * 2000)
    (snap / "link").symlink_to("letter.txt")
    _copy(snap, remote / "docs" / SNAP)
    _copy(snap, source)
    (task_dir / "excludes.lst").write_text("")
    _sent(task_dir, remote, SNAP)
    return task_dir, remote, source


def _sent(task_dir: Path, remote: Path, *snapshots: str) -> None:
    lines = [f"# destination: {remote}/docs", *snapshots]
    (task_dir / "synced_remote.lst").write_text("\n".join(lines) + "\n")


def _check(store, against, **kw) -> Check:
    task_dir, remote, source = store
    return Check(task="docs", snapshot=kw.pop("snapshot", SNAP), against=against,
                 task_dir=task_dir, dir_source=str(source), dir_remote=str(remote), **kw)


def _kinds(status: dict) -> dict[str, str]:
    return {d["path"]: d["kind"] for d in status["differences"]}


def _tree(folder: Path) -> str:
    """A fingerprint of everything in *folder*: names, content, times, rights."""
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        st = path.lstat()
        digest.update(f"{path.relative_to(folder)} {st.st_mode} {st.st_mtime_ns}".encode())
        if path.is_file() and not path.is_symlink():
            digest.update(path.read_bytes())
    return digest.hexdigest()


# --- against the remote store ------------------------------------------------


def test_the_same_snapshot_on_the_remote_store_is_ok(store):
    status = _check(store, REMOTE).run()
    assert status["success"] and status["completed"]
    assert (status["files"], status["bytes"]) == (3, 3008)
    assert status["differences"] == [] and status["faults"] == 0
    assert status["message"] == ("The same as on the remote store: 3 files, 3.0 kB read on "
                                 "both sides")


def test_every_difference_with_the_remote_store_is_a_fault(store):
    task_dir, remote, _ = store
    there = remote / "docs" / SNAP
    _write(there / "photos" / "a.jpg", "A" * 1000)          # the same size and time
    (there / "photos" / "b.jpg").unlink()
    _write(there / "stray.txt", "not in the snapshot")
    (there / "link").unlink()
    (there / "link").symlink_to("elsewhere")
    status = _check(store, REMOTE).run()
    assert not status["success"] and status["completed"]
    assert _kinds(status) == {"photos/a.jpg": DIFFERENT, "photos/b.jpg": MISSING,
                              "stray.txt": EXTRA, "link": DIFFERENT}
    assert (status["faults"], status["changed"]) == (4, 0)
    assert status["message"].startswith("4 differences: ")
    assert status["message"].endswith("with the remote store; 3 files, 3.0 kB read")


def test_rights_and_times_alone_are_not_differences(store):
    _, remote, _ = store
    there = remote / "docs" / SNAP / "letter.txt"
    os.chmod(there, 0o600)
    os.utime(there, (OLD_TIME + 50, OLD_TIME + 50))
    assert _check(store, REMOTE).run()["success"]


def test_a_snapshot_not_sent_yet_is_not_checked(store):
    task_dir, remote, _ = store
    _sent(task_dir, remote)  # the list holds no snapshot
    status = _check(store, REMOTE).run()
    assert not status["success"] and not status["completed"]
    assert "was not sent to the remote store completely yet" in status["message"]
    assert status["files"] == 0


def test_a_list_for_another_destination_does_not_count(store):
    task_dir, remote, _ = store
    _sent(task_dir, Path("/elsewhere"), SNAP)
    assert synced(task_dir, str(remote), "docs") == set()
    assert not _check(store, REMOTE).run()["completed"]


def test_a_remote_store_over_ssh_is_reached_with_the_backups_settings(store, tmp_path):
    task_dir, _, _ = store
    config = tmp_path / "ssh config"
    config.write_text("")
    check = Check(task="docs", snapshot=SNAP, against=REMOTE, task_dir=task_dir,
                  dir_source="/src", dir_remote="me@nas:/backups", ssh_config_file=config)
    cmd = check._command()
    assert cmd[:6] == ["rsync", "-rlDt", "--checksum", "--dry-run", "--delete", "-ii"]
    assert cmd[cmd.index("-e") + 1] == (f"ssh -o BatchMode=yes -o ConnectTimeout=10 "
                                        f"-F '{config}'")
    assert cmd[-2:] == [f"{task_dir / SNAP}/", f"me@nas:/backups/docs/{SNAP}/"]


# --- against the source ------------------------------------------------------


def test_the_same_source_is_ok(store):
    status = _check(store, SOURCE).run()
    assert status["success"]
    assert status["message"].startswith("The same as the source: 3 files")


def test_a_damaged_file_is_told_apart_from_one_that_changed(store):
    _, _, source = store
    _write(source / "photos" / "a.jpg", "X" * 1000)                      # damaged
    _write(source / "photos" / "b.jpg", "edited", mtime=OLD_TIME + 99)  # changed
    _write(source / "letter.txt", "dear ALL", mtime=OLD_TIME + 99)      # same size, new time
    _write(source / "new.txt", "made after the backup")
    (source / "link").unlink()
    status = _check(store, SOURCE).run()
    assert _kinds(status) == {"photos/a.jpg": DAMAGED, "photos/b.jpg": CHANGED,
                              "letter.txt": CHANGED, "new.txt": ADDED, "link": REMOVED}
    assert (status["faults"], status["changed"]) == (1, 4)
    assert not status["success"] and status["completed"]
    # The fault first
    assert status["differences"][0] == {"path": "photos/a.jpg", "kind": DAMAGED}
    assert status["message"].startswith("Against the source: 1 damaged file; "
                                        "4 changed, added or removed since the backup")


def test_changes_since_the_backup_are_not_a_fault(store):
    _, _, source = store
    _write(source / "photos" / "b.jpg", "edited", mtime=OLD_TIME + 99)
    status = _check(store, SOURCE).run()
    assert status["success"]
    assert _kinds(status) == {"photos/b.jpg": CHANGED}


def test_the_tasks_excludes_are_left_out(store):
    task_dir, _, source = store
    (task_dir / "excludes.lst").write_text("*.tmp\n")
    _write(source / "scratch.tmp", "not backed up")
    assert _check(store, SOURCE).run()["differences"] == []


def test_a_source_that_cannot_be_read_does_not_complete(store):
    task_dir, remote, _ = store
    check = Check(task="docs", snapshot=SNAP, against=SOURCE, task_dir=task_dir,
                  dir_source=str(task_dir.parent / "gone"), dir_remote=str(remote))
    status = check.run()
    assert not status["completed"] and not status["success"]
    assert status["message"].startswith("rsync stopped with exit code ")


def test_what_rsync_says_last_is_in_the_message(store):
    class ReadLate:
        """rsync's error output, not read yet when rsync has ended."""

        def __init__(self, output):
            self.output = output

        def __iter__(self):
            time.sleep(0.3)
            yield from self.output

        def close(self):
            self.output.close()

    def popen(cmd, **kwargs):
        proc = subprocess.Popen(["sh", "-c", "echo 'rsync: disk on fire' >&2; exit 12"], **kwargs)
        proc.stderr = ReadLate(proc.stderr)
        return proc

    status = _check(store, SOURCE, popen=popen).run()
    assert not status["completed"]
    assert "disk on fire" in status["message"]


@pytest.mark.parametrize("against", [REMOTE, SOURCE])
def test_the_snapshot_is_never_written(store, against):
    task_dir, remote, source = store
    _write(remote / "docs" / SNAP / "stray.txt", "x")
    _write(source / "photos" / "a.jpg", "X" * 1000)
    _write(source / "new.txt", "y")
    (source / "letter.txt").unlink()
    before = _tree(task_dir / SNAP), _tree(remote), _tree(source)
    _check(store, against).run()
    assert (_tree(task_dir / SNAP), _tree(remote), _tree(source)) == before


def test_many_differences_are_counted_and_the_first_listed(store, monkeypatch):
    _, _, source = store
    monkeypatch.setattr(checking, "MAX_LISTED", 3)
    for i in range(5):
        _write(source / f"new{i}.txt", "n")
    _write(source / "photos" / "a.jpg", "X" * 1000)
    status = _check(store, SOURCE).run()
    assert (status["faults"], status["changed"], status["more"]) == (1, 5, 3)
    assert [d["path"] for d in status["differences"]] == ["photos/a.jpg", "new0.txt", "new1.txt"]
    assert "(the first 3 listed)" in Check._found_text(_with(status))


def _with(status):
    check = Check.__new__(Check)
    check.status = status
    check.against = SOURCE
    return check


def test_a_check_can_be_stopped(store):
    _, _, source = store
    for i in range(300):
        _write(source / "many" / f"{i}.txt", "x")
    check = _check(store, SOURCE)
    check.on_progress = lambda files, size, at: check.stop()
    status = check.run()
    assert status["stopped"] and not status["completed"] and not status["success"]
    assert status["message"].startswith("The check was stopped after ")


def test_a_check_stopped_before_it_starts_runs_nothing(store):
    check = _check(store, REMOTE)
    check.stop()
    status = check.run()
    assert status["stopped"] and status["files"] == 0


def test_an_unknown_comparison_is_refused(store):
    with pytest.raises(ValueError):
        _check(store, "tape")


@pytest.mark.parametrize("line, item", [
    (">fc........ 1000 photos/a.jpg", (">fc........", 1000, "photos/a.jpg")),
    ("*deleting   0 old name.txt", ("*deleting  ", 0, "old name.txt")),
    (".d          4096 ./", (".d         ", 4096, "./")),
    ("rsync: some error", None),
])
def test_rsync_lines_are_read(line, item):
    assert checking._item(line) == item


# --- stored, and the history -------------------------------------------------


def test_checks_are_stored_with_their_differences(tmp_path):
    with LogDB(str(tmp_path / "db")) as db:
        id_check = db.start_check("docs", 100.0, SNAP, SOURCE)
        db.end_check(id_check, {"dt_end": 160.0, "success": False, "completed": True,
                                "files": 3, "bytes": 3008, "faults": 1, "changed": 0,
                                "differences": [{"path": "a", "kind": DAMAGED}],
                                "message": "Against the source: 1 damaged file"})
        db.start_check("docs", 200.0, OLDER, REMOTE, monthly=True)
        (found,) = db.last_checks("docs").values()
        assert found["id"] == id_check and found["differences"] == [{"path": "a",
                                                                       "kind": DAMAGED}]
        assert db.close_open_checks() == 1
        assert db.check(id_check + 1)["interrupted"]
        # Only a check that ended goes into a report
        assert [c["snapshot"] for c in db.unreported_checks()] == [SNAP]
        assert [c["id"] for c in db.checks_between(50, 150)] == [id_check]
        db.mark_checks_reported([id_check])
        assert db.unreported_checks() == []


# --- in the web app ----------------------------------------------------------


@pytest.fixture
def web(app, store):
    task_dir, remote, source = store
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(task_dir.parent), "dir_backup_remote": str(remote),
        "tasks": [{"name": "docs", "dir_source": str(source)}],
    }))
    return store


def _wait_for_the_run():
    deadline = time.monotonic() + 10
    while runs.is_run_active() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not runs.is_run_active()


def test_the_snapshot_list_offers_a_check(client, web):
    task_dir, remote, _ = web
    (task_dir / OLDER).mkdir()
    html = client.get("/snapshots/docs/").get_data(as_text=True)
    assert html.count('name="against" value="source"') == 2
    # Only a snapshot that was sent can be checked against the remote store
    remote_buttons = html.split('name="against" value="remote"')[1:]
    assert "disabled" not in remote_buttons[0].split(">")[0]
    assert "disabled" in remote_buttons[1].split(">")[0]


def test_the_snapshot_list_says_how_long_each_is_kept(client, web):
    task_dir, _, _ = web
    today = date.today()
    newest, first, gone = ((today - timedelta(days=d)).isoformat() for d in (0, 10, 9))
    for name in (newest, first, gone):
        (task_dir / name).mkdir(exist_ok=True)
    html = client.get("/snapshots/docs/").get_data(as_text=True)
    row = html.split(f">{newest}</a>")[1].split("</tr>")[0]
    until = retention([newest, first, gone])[newest]["until"]
    assert ">Daily</span>" in row and f"until {until}" in row
    if today.weekday() != 2 and first[:7] == gone[:7]:  # not the first of its week or month
        row = html.split(f">{gone}</a>")[1].split("</tr>")[0]
        assert "Goes at the next backup" in row
    assert 'user/retention/#retention-policy"' in html


def test_a_check_runs_and_goes_into_the_history(app, client, web):
    _, _, source = web
    _write(source / "photos" / "a.jpg", "X" * 1000)
    response = client.post(f"/snapshots/docs/{SNAP}/check", data={"against": "source"})
    assert response.headers["Location"] == "/activity/"
    _wait_for_the_run()
    snap = state.snapshot()
    assert (snap["kind"], snap["success"]) == ("check", False)
    assert [(s["name"], s["state"]) for s in snap["steps"]] == [("check", "failed")]
    assert snap["check"]["files"] == snap["check"]["files_total"] == 3
    assert snap["restore"] is None and not snap["stoppable"]
    (run,) = get_task_history(app.config["DB_PATH"])
    assert (run["kind"], run["task"], run["success"]) == ("check", "docs", False)
    assert run["steps"][0]["dir_from"] == SNAP and run["steps"][0]["dir_to"] == "source"
    history = client.get("/activity/").get_data(as_text=True)
    assert ">Check</span>" in history and "1 damaged file" in history
    result = client.get(f"/snapshots/docs/checks/{run['steps'][0]['id']}").get_data(as_text=True)
    assert "photos/a.jpg" in result and ">Damaged</span>" in result
    listing = client.get("/snapshots/docs/").get_data(as_text=True)
    assert "1 damaged</span>" in listing


def test_a_check_does_not_count_as_a_backup(app, client, web):
    client.post(f"/snapshots/docs/{SNAP}/check", data={"against": "remote"})
    _wait_for_the_run()
    with LogDB(str(app.config["DB_PATH"])) as db:
        assert db.get_tasks_last_success() == {}
        assert db.runs_between(0, time.time() + 1) == []
        (found,) = db.checks()
    assert found["success"]


def test_a_choice_of_what_to_check_against_is_needed(client, web):
    response = client.post(f"/snapshots/docs/{SNAP}/check", data={"against": "tape"})
    assert response.headers["Location"] == "/snapshots/docs/"
    assert not runs.is_run_active()


@pytest.mark.parametrize("url", [f"/snapshots/other/{SNAP}/check",
                                 "/snapshots/docs/2020-01-01/check"])
def test_only_a_snapshot_of_a_task_is_checked(client, web, url):
    assert client.post(url, data={"against": "source"}).status_code == 404


def test_the_result_of_another_task_is_not_shown(app, client, web):
    with LogDB(str(app.config["DB_PATH"])) as db:
        id_check = db.start_check("other", 1.0, SNAP, SOURCE)
    assert client.get(f"/snapshots/docs/checks/{id_check}").status_code == 404
    assert client.get("/snapshots/docs/checks/999").status_code == 404


def test_no_check_starts_while_a_backup_runs(client, web):
    assert runs.try_reserve_run()
    try:
        response = client.post(f"/snapshots/docs/{SNAP}/check", data={"against": "source"})
        assert response.headers["Location"] == "/snapshots/docs/"
        page = client.get("/snapshots/docs/").get_data(as_text=True)
        for against in ("remote", "source"):
            assert "disabled" in page.split(f'name="against" value="{against}"')[1].split(">")[0]
    finally:
        runs.release_run()


def test_a_backup_of_the_task_from_the_command_line_holds_a_check_off(app, web):
    task_dir, _, _ = web
    assert runs.try_reserve_run()
    with hold_task_lock(task_dir) as locked:
        assert locked
        runs.run_checks(app, [_check(web, SOURCE)])
    (run,) = get_task_history(app.config["DB_PATH"])
    assert not run["success"]
    assert "from the command line" in run["steps"][0]["skip_reason"]


def test_a_running_check_can_be_stopped_from_the_progress_view(app, client, web, monkeypatch):
    started, release = threading.Event(), threading.Event()
    real_rsync = Check._rsync

    def slow_rsync(self):
        started.set()
        assert release.wait(5)
        return real_rsync(self)

    monkeypatch.setattr(Check, "_rsync", slow_rsync)
    client.post(f"/snapshots/docs/{SNAP}/check", data={"against": "source"})
    assert started.wait(5)
    page = client.get("/activity/").get_data(as_text=True)
    assert 'id="stop-form"' in page and "Stop the check" in page
    assert state.snapshot()["stoppable"]
    response = client.post("/progress/stop")
    assert response.headers["Location"] == "/activity/"
    assert state.snapshot()["stopping"]
    release.set()
    _wait_for_the_run()
    (found,) = LogDB(str(app.config["DB_PATH"])).checks()
    assert found["stopped"] and not found["success"]
    snap = state.snapshot()
    assert snap["success"] and snap["stopped"]
    assert [step["state"] for step in snap["steps"]] == ["stopped"]
    page = client.get("/activity/").get_data(as_text=True)
    badge = page.split('id="status-badge"')[1].split("</span>")[0]
    assert "Stopped" in badge and "bg-secondary" in badge


@pytest.mark.parametrize("damaged, ended, level", [(False, "stopped", "INFO"),
                                                   (True, "failed", "ERROR")])
def test_the_step_of_a_stopped_check_failed_only_with_a_fault(store, caplog, damaged, ended,
                                                              level):
    if damaged:
        _write(store[1] / "docs" / SNAP / "letter.txt", "other")
    check = _check(store, REMOTE)
    check.on_progress = lambda files, size, at: at == "letter.txt" and check.stop()
    with caplog.at_level("INFO", logger="backup_server"):
        assert check.run()["stopped"]
    record = [r for r in caplog.records if getattr(r, "progress", None)][-1]
    assert record.levelname == level
    state.start(task_name="check", kind="check")
    runs._apply_progress_event(record.progress)
    assert state.snapshot()["steps"][0]["state"] == ended
    state.finish(success=False)


def test_stopping_without_a_check_does_nothing(client, web):
    response = client.post("/progress/stop")
    assert response.status_code == 302
    assert not runs.stop_run()


def test_a_check_a_restart_interrupted_is_marked(app, web):
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.start_check("docs", time.time(), SNAP, REMOTE)
    (run,) = get_task_history(app.config["DB_PATH"])
    assert run["going"]
    runs.close_open_jobs(app)
    (run,) = get_task_history(app.config["DB_PATH"])
    assert (run["going"], run["interrupted"]) == (False, True)
    assert run["steps"][0]["skip_reason"] == INTERRUPTED_CHECK


def test_checking_needs_a_login(app, client, web):
    app.config["APP_ENV"] = "production"
    response = client.post(f"/snapshots/docs/{SNAP}/check", data={"against": "source"})
    assert response.status_code == 302
    assert client.post("/progress/stop").status_code == 302
    assert not runs.is_run_active()


# --- the monthly check -------------------------------------------------------


def _midnight(day: str) -> datetime:
    return datetime.fromisoformat(f"{day}T00:00:00").replace(tzinfo=server_zone())


@pytest.mark.parametrize("crons, hour", [
    ([], 1),
    (["0 1 * * *"], 2),
    (["30 1 * * *", "0 2 * * *"], 3),
    (["0 * * * *"], 1),     # every hour has a backup: the check waits for one
    (["0 1 * * mon"], 2),   # 2027-03-01 is a Monday
    (["0 1 * * tue"], 1),
    (["0 1 2 * *"], 1),     # on the 2nd, not on the 1st
])
def test_the_monthly_check_takes_the_first_free_hour(crons, hour):
    assert monthly_check.free_hour(crons, _midnight("2027-03-01")) == hour


def test_the_monthly_check_is_planned_for_the_night(app, web):
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        **yaml.safe_load(app.config["CONFIG_PATH"].read_text()),
        "schedule": {"cron": "0 1 * * *", "enabled": True},
    }))
    jobs = []

    class Sched:
        def add_job(self, func, trigger, **kw):
            jobs.append((func, trigger, kw))

    at = monthly_check.plan_monthly_check(app, Sched(), now=_midnight("2027-03-01"))
    assert at.hour == 2
    ((func, trigger, kw),) = jobs
    assert (func, trigger, kw["run_date"]) == (monthly_check.run_monthly_check, "date", at)


class _Sched:
    def __init__(self):
        self.jobs = []

    def add_job(self, func, trigger, **kw):
        self.jobs.append((func, trigger, kw))


def _at(moment: str) -> datetime:
    return datetime.fromisoformat(moment).replace(tzinfo=server_zone())


def test_a_restart_in_the_first_night_plans_the_monthly_check_again(app, web):
    sched = _Sched()
    now = _at("2027-03-01T03:30:00")
    at = monthly_check.catch_up(app, sched, now)
    # The free hour, 01:00, has gone by: the check runs in a minute
    assert at == now + timedelta(minutes=1)
    ((func, trigger, kw),) = sched.jobs
    assert (func, trigger, kw["run_date"]) == (monthly_check.run_monthly_check, "date", at)


def test_a_restart_before_the_free_hour_keeps_it(app, web):
    assert monthly_check.catch_up(app, _Sched(), _at("2027-03-01T00:30:00")) \
        == _at("2027-03-01T01:00:00")


@pytest.mark.parametrize("moment", [
    "2027-03-01T00:02:00",   # before 00:05: the monthly plan still comes
    "2027-03-01T06:00:00",   # after the last hour the check may start at
    "2027-03-02T03:00:00",   # not the first of the month
])
def test_a_restart_outside_the_first_night_plans_nothing(app, web, moment):
    sched = _Sched()
    assert monthly_check.catch_up(app, sched, _at(moment)) is None
    assert sched.jobs == []


def test_a_restart_after_the_monthly_check_started_plans_the_trial_alone(app, web):
    with LogDB(str(app.config["DB_PATH"])) as log_db:
        log_db.start_check("t", _at("2027-03-01T01:00:00").timestamp(), "2027-02-28",
                           "remote", monthly=True)
        log_db.start_check("t", _at("2027-03-01T02:00:00").timestamp(), "2027-02-28",
                           "remote", monthly=False)
    sched = _Sched()
    now = _at("2027-03-01T03:30:00")
    assert monthly_check.catch_up(app, sched, now) == now + timedelta(minutes=1)
    ((func, _, kw),) = sched.jobs
    assert (func, kw["args"]) == (monthly_check.run_monthly_check, [app, False])


def test_a_restart_after_the_monthly_trial_started_plans_nothing(app, web):
    with LogDB(str(app.config["DB_PATH"])) as log_db:
        log_db.trials.start("t", _at("2027-03-01T02:00:00").timestamp(), monthly=True)
    sched = _Sched()
    assert monthly_check.catch_up(app, sched, _at("2027-03-01T03:30:00")) is None
    assert sched.jobs == []


def test_a_check_by_hand_that_night_does_not_count_as_the_monthly_one(app, web):
    with LogDB(str(app.config["DB_PATH"])) as log_db:
        log_db.start_check("t", _at("2027-03-01T02:00:00").timestamp(), "2027-02-28",
                           "remote", monthly=False)
    assert monthly_check.catch_up(app, _Sched(), _at("2027-03-01T03:30:00")) is not None


def test_the_monthly_check_can_be_switched_off(app, web):
    config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    app.config["CONFIG_PATH"].write_text(yaml.dump({**config, "monthly_check": False}))
    assert monthly_check.plan_monthly_check(app, None) is None
    assert monthly_check_errors({"monthly_check": False}) == []
    assert monthly_check_errors({"monthly_check": "no"}) != []


def test_the_monthly_check_takes_the_newest_snapshot_that_was_sent(app, web):
    task_dir, remote, _ = web
    _copy(task_dir / SNAP, task_dir / "2026-12-25")  # newer, not sent yet
    (check,) = checks.monthly_checks(app)
    assert (check.snapshot, check.against, check.monthly) == (SNAP, REMOTE, True)
    _sent(task_dir, remote)
    (check,) = checks.monthly_checks(app)
    assert check.snapshot == "2026-12-25"  # none was sent: the newest, which says so


def test_the_monthly_check_runs_every_task_as_one_run(app, web, monkeypatch):
    sent = []
    monkeypatch.setattr(run_kinds, "tell_checks",
                        lambda app, statuses: sent.append(statuses))
    monkeypatch.setattr(monthly_check, "trials", lambda *_args, **_more: [])
    monthly_check.run_monthly_check(app)
    assert not runs.is_run_active()
    (found,) = LogDB(str(app.config["DB_PATH"])).checks()
    assert found["monthly"] and found["success"]
    assert state.snapshot()["task_name"] == "Monthly check of 1 task against the remote store"
    ((status,),) = sent
    assert status["monthly"] and status["success"]


# --- the emails --------------------------------------------------------------


def _text(message) -> str:
    """The plain text of an email."""
    for part in message.walk():
        if part.get_content_type() == "text/plain":
            return part.get_payload(decode=True).decode()
    raise AssertionError("no plain text")


def _status(**kw) -> dict:
    return {"task": "docs", "snapshot": SNAP, "against": REMOTE, "dt_start": OLD_TIME,
            "success": False, "completed": True, "stopped": False, "monthly": False,
            "faults": 0, "differences": [], "more": 0, "message": "text", **kw}


@pytest.mark.parametrize("status, email", [
    (_status(success=True), False),
    (_status(faults=2), True),
    (_status(faults=2, stopped=True, completed=False), False),
    (_status(completed=False), False),               # by hand: the person sees it
    (_status(completed=False, monthly=True), True),  # the monthly check could not be done
])
def test_what_is_emailed_at_once(status, email):
    assert needs_email(status) is email


def test_the_email_lists_the_differences():
    differences = [{"path": f"f{i}", "kind": DIFFERENT} for i in range(60)]
    message = compose([_status(faults=60, differences=differences, more=5)], "a@x",
                      ["r@x", "admin@x"])
    assert message["Subject"] == ("Snapshot check: 60 differences with the remote store "
                                  f"in docs {SNAP}")
    assert message["CC"] == "admin@x"
    text = _text(message)
    assert "- different: f49" in text and "f50" not in text
    assert "… and 15 more; the run history lists them." in text
    assert subject([_status(against=SOURCE, faults=1)]) == (f"Snapshot check: 1 damaged file "
                                                             f"in docs {SNAP}")
    assert subject([_status(completed=False, monthly=True)]).startswith("Snapshot check could not")


def test_a_fault_is_emailed_when_the_check_ends(app, client, web, monkeypatch):
    _, remote, _ = web
    _write(remote / "docs" / SNAP / "stray.txt", "x")
    config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    app.config["CONFIG_PATH"].write_text(yaml.dump({**config, "email_sender": "a@x",
                                                    "email_report": "r@x"}))
    sent = []

    class Server:
        def send(self, sender, recipients, message):
            sent.append((recipients, message))

    monkeypatch.setattr("web.tell.configured_server", lambda app, sender: Server())
    client.post(f"/snapshots/docs/{SNAP}/check", data={"against": "remote"})
    _wait_for_the_run()
    ((recipients, message),) = sent
    assert recipients == ["r@x"]
    assert "extra: stray.txt" in _text(message_from_string(message))


def test_checks_are_in_the_next_report(tmp_path):
    with LogDB(str(tmp_path / "db")) as db:
        id_check = db.start_check("docs", OLD_TIME, SNAP, REMOTE)
        db.end_check(id_check, _status(success=True, message="The same as on the remote store"))
        checks = db.unreported_checks()
        report = EmailReport(email_sender="a@x", email_recipient="r@x", email_admin="",
                             db_log=db, send=lambda *a: None)
        text = _text(report._compose_mail([], [], checks))
    assert "Snapshot checks since the last report:" in text
    assert f"docs {SNAP} against the remote store" in text and "OK. The same as" in text
    assert describe_checks(checks)[0]["ok"]


def test_checks_are_in_the_weekly_summary(tmp_path):
    with LogDB(str(tmp_path / "db")) as db:
        id_check = db.start_check("docs", OLD_TIME, SNAP, SOURCE)
        db.end_check(id_check, _status(against=SOURCE, faults=1, message="1 damaged file"))
        summary = summarise(db, ["docs"], OLD_TIME - 10, OLD_TIME + 10)
    (line,) = summary["checks"]
    assert (line["id"], line["ok"], line["against"]) == (id_check, False, "the source")


def test_the_report_marks_its_checks_reported(tmp_path, monkeypatch):
    import backup_server.main as main_module

    reported = []

    class Email:
        def __init__(self, **kw):
            pass

        def send_mail(self, lst_task_status, notices=None, checks=None, no_copy=None,
                      trials=None):
            reported.append([c["snapshot"] for c in checks])
            return True

    monkeypatch.setattr(main_module, "EmailReport", Email)
    monkeypatch.setattr(main_module, "mail_server", lambda *a: type("S", (), {"send": None}))
    backup = {"email_sender": "a@x", "email_report": "r@x", "email_admin": "",
              "email_when": "every_run"}
    with LogDB(str(tmp_path / "db")) as db:
        db.end_check(db.start_check("docs", OLD_TIME, SNAP, REMOTE), _status(success=True))
        main_module._report(backup, {}, db, [], None)
        main_module._report(backup, {}, db, [], None)
    assert reported == [[SNAP], []]


def test_the_subject_names_the_snapshot_of_one_check():
    assert subject([_status(faults=1)]) == (f"Snapshot check: 1 difference with the remote "
                                            f"store in docs {SNAP}")


def test_a_file_that_cannot_be_read_does_not_pass(store):
    task_dir, _, _ = store
    unreadable = task_dir / SNAP / "photos" / "a.jpg"
    os.chmod(unreadable, 0)
    try:
        if os.access(unreadable, os.R_OK):
            pytest.skip("running as root: every file can be read")
        status = _check(store, REMOTE).run()
    finally:
        os.chmod(unreadable, 0o644)
    assert not status["success"]
    assert _kinds(status) == {"photos/a.jpg": DIFFERENT}


def test_subprocess_is_not_left_running(store):
    check = _check(store, SOURCE)
    check.run()
    assert check._proc is None
