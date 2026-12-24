"""Restore a file or folder of a snapshot to the source (#103)."""

import io
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
import yaml

from backup_server import restore as restoring
from backup_server.backup_task import hold_task_lock
from backup_server.database import INTERRUPTED_RESTORE, LogDB
from backup_server.restore import Count, Restore, count, target_of
from web import scheduler
from web.dashboard_data import get_task_history
from web.run_state import state

SNAP = "2026-12-18"
OLD_TIME = 1_700_000_000
pytestmark = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")
as_root = os.geteuid() == 0


def _write(path: Path, text: str, mtime: float = OLD_TIME, mode: int = 0o644) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.chmod(path, mode)
    os.utime(path, (mtime, mtime))
    return path


@pytest.fixture
def setup(tmp_path):
    """A task whose source is a local folder, and a snapshot of it."""
    store, source = tmp_path / "store", tmp_path / "source"
    snap = store / "docs" / SNAP
    _write(snap / "letter.txt", "as it was", mode=0o600)
    _write(snap / "work" / "a.txt", "a then")
    _write(snap / "work" / "sub" / "b.txt", "b then")
    _write(source / "letter.txt", "changed since", mtime=OLD_TIME + 99)
    _write(source / "work" / "a.txt", "a now", mtime=OLD_TIME + 99)
    _write(source / "work" / "extra.txt", "made after the snapshot")
    return store, source, snap


def _restore(setup, path, keep=False, **kw) -> Restore:
    store, source, snap = setup
    return Restore(task="docs", snapshot=SNAP, path=path, place=snap / path,
                   dir_source=str(source), keep=keep, **kw)


# --- where it goes ------------------------------------------------------------------


@pytest.mark.parametrize("source, path, expected", [
    ("/data", "a/b.txt", (None, "/data/a/b.txt")),
    ("/data/", "a", (None, "/data/a")),
    ("/", "etc/x", (None, "/etc/x")),
    ("mark@desk:/home/mark", "docs/a b.txt", ("mark@desk", "/home/mark/docs/a b.txt")),
])
def test_a_path_goes_back_to_the_same_path_in_the_source(source, path, expected):
    assert target_of(source, path) == expected


def test_the_kept_version_is_named_after_the_time_of_the_restore():
    stamp = time.mktime((2026, 12, 20, 14, 5, 9, 0, 0, -1))
    assert restoring.aside_name("/data/a", stamp) == "/data/a.before-restore-2026-12-20-140509"


def test_counting_stops_at_its_time_limit(setup):
    _, _, snap = setup
    assert count(snap / "work") == Count(files=2, size=12, complete=True)
    assert count(snap / "letter.txt").files == 1
    assert count(snap / "work", budget=-1).complete is False


# --- replacing ----------------------------------------------------------------------


def test_a_file_is_put_back_with_its_rights_and_times(setup):
    _, source, _ = setup
    status = _restore(setup, "letter.txt").run()
    assert status["success"], status["message"]
    restored = source / "letter.txt"
    assert restored.read_text() == "as it was"
    assert restored.stat().st_mtime == OLD_TIME
    assert restored.stat().st_mode & 0o777 == 0o600
    assert (status["files"], status["written"], status["aside"]) == (1, 1, None)
    assert "Restored 1 file" in status["message"]


def test_replacing_a_folder_adds_and_overwrites_and_deletes_nothing(setup):
    _, source, _ = setup
    seen = []
    status = _restore(setup, "work", on_progress=lambda *a: seen.append(a)).run()
    assert status["success"], status["message"]
    assert (source / "work" / "a.txt").read_text() == "a then"
    assert (source / "work" / "sub" / "b.txt").read_text() == "b then"
    assert (source / "work" / "extra.txt").exists()
    assert (status["files"], status["bytes"], status["written"]) == (2, 12, 2)
    assert seen[-1][:2] == (2, 12)


def test_files_that_are_the_same_already_are_counted_but_not_written(setup):
    _, source, _ = setup
    _restore(setup, "work").run()
    status = _restore(setup, "work").run()
    assert (status["files"], status["written"]) == (2, 0)
    assert status["message"] == (f"Restored 2 files to {source / 'work'} on this machine; "
                                 "all were the same already")


# --- keeping the current version beside it -----------------------------------------


def test_keeping_moves_the_current_folder_aside_and_restores_it_whole(setup):
    _, source, _ = setup
    restore = _restore(setup, "work", keep=True, now=lambda: OLD_TIME)
    status = restore.run()
    assert status["success"], status["message"]
    aside = Path(restoring.aside_name(str(source / "work"), OLD_TIME))
    assert status["aside"] == str(aside)
    assert sorted(p.name for p in (source / "work").iterdir()) == ["a.txt", "sub"]
    assert (aside / "extra.txt").exists() and (aside / "a.txt").read_text() == "a now"
    assert "the current version is now" in status["message"]


def test_a_second_restore_in_the_same_second_does_not_overwrite_the_first(setup):
    _, source, _ = setup
    assert _restore(setup, "letter.txt", keep=True, now=lambda: OLD_TIME).run()["success"]
    status = _restore(setup, "letter.txt", keep=True, now=lambda: OLD_TIME).run()
    assert not status["success"]
    assert "exists already" in status["message"]
    assert "Nothing was restored" in status["message"]


def test_a_file_whose_folders_are_gone_gets_them_back(setup):
    _, source, _ = setup
    shutil.rmtree(source / "work")
    status = _restore(setup, "work/sub/b.txt", keep=True).run()
    assert status["success"], status["message"]
    assert (source / "work" / "sub" / "b.txt").read_text() == "b then"
    assert status["aside"] is None


# --- when it cannot write -----------------------------------------------------------


@pytest.mark.skipif(as_root, reason="root may write anywhere")
def test_a_folder_it_may_not_write_to_changes_nothing(setup):
    _, source, _ = setup
    os.chmod(source / "work", 0o555)
    try:
        status = _restore(setup, "work/a.txt").run()
    finally:
        os.chmod(source / "work", 0o755)
    assert not status["success"]
    assert status["message"] == (f"Cannot write to {source / 'work'} on this machine: the file "
                                 "system is read-only, or Mnemosynce may not write there. "
                                 "Nothing was changed.")
    assert (source / "work" / "a.txt").read_text() == "a now"


@pytest.mark.skipif(as_root, reason="root may write anywhere")
def test_a_read_only_mount_says_so(setup, monkeypatch):
    _, source, _ = setup
    monkeypatch.setattr(restoring, "_read_only", lambda folder: True)
    os.chmod(source, 0o555)
    try:
        status = _restore(setup, "letter.txt", keep=True).run()
    finally:
        os.chmod(source, 0o755)
    assert "mounted read-only" in status["message"]
    assert ":ro" in status["message"]
    assert (source / "letter.txt").read_text() == "changed since"
    assert not list(source.glob("*.before-restore-*"))


def test_a_folder_does_not_replace_a_file(setup):
    _, source, _ = setup
    (source / "work").rename(source / "w")
    _write(source / "work", "a file now")
    status = _restore(setup, "work").run()
    assert "keep the current version beside it" in status["message"]
    assert (source / "work").read_text() == "a file now"


def test_a_restore_that_fails_halfway_says_where_it_stopped(setup):
    _, source, _ = setup
    _write(source / "work" / "sub" / "b.txt" / "in the way.txt", "a folder where a file was")
    status = _restore(setup, "work").run()
    assert not status["success"]
    assert status["message"] == (
        f"rsync stopped with exit code 23 after 1 file, at {source / 'work' / 'sub'}: could not "
        "make way for new regular file: sub/b.txt. What it wrote stays.")
    assert "What it wrote stays" in status["message"]
    assert (source / "work" / "a.txt").read_text() == "a then"


# --- a source on another machine ----------------------------------------------------


class _FakeProc:
    def __init__(self, out: str, err: str = "", code: int = 0):
        self.stdout, self.stderr, self.code = io.StringIO(out), io.StringIO(err), code

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def wait(self):
        return self.code


def test_a_remote_source_is_written_to_over_ssh(setup, tmp_path):
    _, _, snap = setup
    calls, rsyncs = [], []

    def runner(cmd, **kw):
        calls.append((cmd, kw["input"]))
        out = ("kind=file\nfolder=/home/mark/my docs\nfolder_is_dir=1\nfolder_writable=1\n"
               "writable=0\n") if "kind=" in kw["input"] else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")

    def popen(cmd, **kw):
        rsyncs.append(cmd)
        return _FakeProc(">f.st...... 9 letter.txt\n")

    config = tmp_path / "ssh config"
    restore = Restore(task="docs", snapshot=SNAP, path="letter.txt", place=snap / "letter.txt",
                      dir_source="mark@desk:/home/mark/my docs", keep=True,
                      ssh_config_file=config, runner=runner, popen=popen, now=lambda: OLD_TIME)
    status = restore.run()
    assert status["success"], status["message"]
    check, prepare = calls
    assert check[0][:3] == ["ssh", "-F", str(config)]
    assert check[0][-2:] == ["mark@desk", "sh -s -- '/home/mark/my docs/letter.txt'"]
    assert check[1] == restoring.CHECK_SCRIPT
    aside = restoring.aside_name("/home/mark/my docs/letter.txt", OLD_TIME)
    assert prepare[0][-1] == ("sh -s -- '/home/mark/my docs/letter.txt' "
                              f"'{aside}' '/home/mark/my docs'")
    (rsync,) = rsyncs
    assert rsync[rsync.index("-e") + 1] == (
        f"ssh -o BatchMode=yes -o ConnectTimeout=10 -F '{config}'")
    assert rsync[-2:] == [str(snap / "letter.txt"), "mark@desk:/home/mark/my docs/letter.txt"]
    assert "--numeric-ids" in rsync and "--delete" not in rsync
    assert status["aside"] == aside


def test_a_remote_user_without_write_rights_is_named(setup):
    _, _, snap = setup

    def runner(cmd, **kw):
        return subprocess.CompletedProcess(
            cmd, 0, "kind=file\nfolder=/srv\nfolder_is_dir=1\nfolder_writable=0\n", "")

    restore = Restore(task="docs", snapshot=SNAP, path="letter.txt", place=snap / "letter.txt",
                      dir_source="backup@nas:/srv", runner=runner,
                      popen=lambda *a, **k: pytest.fail("rsync must not run"))
    status = restore.run()
    assert status["message"] == ("Cannot write to /srv on nas: the file system is read-only, "
                                 "or backup may not write there. Nothing was changed.")


def test_a_host_that_cannot_be_reached_changes_nothing(setup):
    _, _, snap = setup

    def runner(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 255, "", "ssh: connect to host nas: No route\n")

    restore = Restore(task="docs", snapshot=SNAP, path="letter.txt", place=snap / "letter.txt",
                      dir_source="backup@nas:/srv", runner=runner)
    message = restore.run()["message"]
    assert message == ("Could not reach nas to check /srv/letter.txt: ssh: connect to host nas: "
                       "No route. Nothing was changed.")


def test_an_ssh_config_path_with_both_quotes_is_refused():
    assert restoring.rsync_ssh_command(None) == "ssh -o BatchMode=yes -o ConnectTimeout=10"
    assert restoring.rsync_ssh_command(Path("/a'b")).endswith('-F "/a\'b"')
    with pytest.raises(ValueError):
        restoring.rsync_ssh_command(Path("/a'b\"c"))


@pytest.mark.parametrize("line, item", [
    (".f          3 one", ("f", False, 3, "one")),
    (">f+++++++++ 4 a b.txt", ("f", True, 4, "a b.txt")),
    ("cd+++++++++ 60 sub/", ("d", True, 60, "sub/")),
    ("sending incremental file list", None),
])
def test_rsync_lines_are_read(line, item):
    assert restoring._item(line) == item


# --- in the web app -----------------------------------------------------------------


@pytest.fixture
def web(app, setup):
    store, source, _ = setup
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(store), "dir_backup_remote": "/r",
        "tasks": [{"name": "docs", "dir_source": str(source)}],
    }))
    return setup


def _wait_for_the_run():
    deadline = time.monotonic() + 10
    while scheduler.is_run_active() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not scheduler.is_run_active()


def test_the_page_says_what_will_happen(client, web):
    _, source, _ = web
    html = client.get(f"/snapshots/docs/{SNAP}/restore?path=work").get_data(as_text=True)
    assert f"{SNAP}/work/" in html
    assert f"{source / 'work'}/" in html and "this machine" in html
    assert "2 files, 12 B" in html
    assert 'name="mode" value="replace"' in html and 'name="mode" value="keep"' in html
    assert "work.before-restore-" in html
    assert "restore-busy" not in html


@pytest.mark.parametrize("path", ["", "nothing", "../docs", "work/../../x"])
def test_only_a_file_or_folder_of_the_snapshot_restores(client, web, path):
    assert client.get(f"/snapshots/docs/{SNAP}/restore?path={path}").status_code == 404
    assert client.post(f"/snapshots/docs/{SNAP}/restore",
                       data={"path": path, "mode": "replace"}).status_code == 404


def test_a_link_does_not_restore(client, web):
    _, _, snap = web
    (snap / "link").symlink_to("letter.txt")
    assert client.get(f"/snapshots/docs/{SNAP}/restore?path=link").status_code == 404


def test_the_browser_offers_a_restore(client, web):
    html = client.get(f"/snapshots/docs/{SNAP}/?path=work").get_data(as_text=True)
    assert f'href="/snapshots/docs/{SNAP}/restore?path=work"' in html  # this folder
    assert f'href="/snapshots/docs/{SNAP}/restore?path=work/a.txt"' in html
    root = client.get(f"/snapshots/docs/{SNAP}/").get_data(as_text=True)
    assert 'id="restore-folder"' not in root


def test_a_restore_runs_and_goes_into_the_history(app, client, web):
    _, source, _ = web
    response = client.post(f"/snapshots/docs/{SNAP}/restore",
                           data={"path": "letter.txt", "mode": "replace"})
    assert response.headers["Location"] == "/progress/"
    _wait_for_the_run()
    assert (source / "letter.txt").read_text() == "as it was"
    snap = state.snapshot()
    assert (snap["kind"], snap["success"]) == ("restore", True)
    assert [s["name"] for s in snap["steps"]] == ["restore"]
    assert snap["steps"][0]["state"] == "success"
    assert snap["restore"]["files"] == snap["restore"]["files_total"] == 1
    (run,) = get_task_history(app.config["DB_PATH"])
    assert (run["kind"], run["task"], run["success"], run["mode"]) == (
        "restore", "docs", True, "replace")
    assert run["steps"][0]["dir_from"] == f"{SNAP}/letter.txt"
    assert run["steps"][0]["dir_to"] == str(source / "letter.txt")
    progress = client.get("/progress/").get_data(as_text=True)
    assert 'id="step-restore"' in progress and 'id="restore-fill"' in progress
    history = client.get("/dashboard/history").get_data(as_text=True)
    assert ">Restore</span>" in history and "Restored 1 file" in history


def test_a_restore_does_not_count_as_a_backup(app, client, web):
    client.post(f"/snapshots/docs/{SNAP}/restore", data={"path": "work", "mode": "keep"})
    _wait_for_the_run()
    with LogDB(str(app.config["DB_PATH"])) as db:
        assert db.get_tasks_last_success() == {}
        assert db.runs_between(0, time.time() + 1) == []


def test_a_choice_is_needed(client, web):
    response = client.post(f"/snapshots/docs/{SNAP}/restore", data={"path": "work"})
    assert response.headers["Location"] == f"/snapshots/docs/{SNAP}/restore?path=work"
    assert not scheduler.is_run_active()


def test_no_restore_starts_while_a_backup_runs(client, web):
    _, source, _ = web
    assert scheduler.try_reserve_run()
    try:
        page = client.get(f"/snapshots/docs/{SNAP}/restore?path=work").get_data(as_text=True)
        assert "restore-busy" in page
        response = client.post(f"/snapshots/docs/{SNAP}/restore",
                               data={"path": "letter.txt", "mode": "replace"})
        assert response.headers["Location"].endswith("restore?path=letter.txt")
    finally:
        scheduler.release_run()
    assert (source / "letter.txt").read_text() == "changed since"


def test_no_backup_starts_while_a_restore_runs(app, client, web, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow_run(self, total=None, on_count=None):
        started.set()
        assert release.wait(5)
        return self.refuse("The restore stopped on an error: by the test")

    monkeypatch.setattr(Restore, "run", slow_run)
    backups = []
    monkeypatch.setattr(scheduler, "_run_with_live_output", lambda *a, **k: backups.append(a))
    client.post(f"/snapshots/docs/{SNAP}/restore", data={"path": "work", "mode": "replace"})
    try:
        assert started.wait(5)
        client.post("/schedule/run-now")
        assert backups == []
        assert state.snapshot()["kind"] == "restore"
    finally:
        release.set()
    _wait_for_the_run()


def test_a_backup_of_the_task_from_the_command_line_holds_it_off(app, web):
    store, source, snap = web
    restore = Restore(task="docs", snapshot=SNAP, path="letter.txt", place=snap / "letter.txt",
                      dir_source=str(source))
    assert scheduler.try_reserve_run()
    with hold_task_lock(store / "docs") as locked:
        assert locked
        scheduler.run_restore(app, restore, store / "docs")
    assert not scheduler.is_run_active()
    assert (source / "letter.txt").read_text() == "changed since"
    (run,) = get_task_history(app.config["DB_PATH"])
    assert not run["success"]
    assert "from the command line" in run["steps"][0]["skip_reason"]


def test_a_restore_a_restart_interrupted_is_marked(app, client, web):
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.start_restore("docs", time.time(), SNAP, "work", "/x", "replace")
    (run,) = get_task_history(app.config["DB_PATH"])
    assert run["going"]
    scheduler.close_open_restores(app)
    (run,) = get_task_history(app.config["DB_PATH"])
    assert (run["going"], run["interrupted"]) == (False, True)
    assert run["steps"][0]["skip_reason"] == INTERRUPTED_RESTORE


def test_restoring_needs_a_login(app, client, web):
    app.config["APP_ENV"] = "production"
    assert client.get(f"/snapshots/docs/{SNAP}/restore?path=work").status_code == 302
    response = client.post(f"/snapshots/docs/{SNAP}/restore",
                           data={"path": "work", "mode": "replace"})
    assert response.status_code == 302
    assert not scheduler.is_run_active()
