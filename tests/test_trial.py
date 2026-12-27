"""Trying a restore: which files are fetched from the remote store, what is found when one is not
as it is here, and that nothing is left behind or written elsewhere (#440).

These run rsync and the scripts in folders on this machine, with an ``ssh`` that runs them here;
``test_functional.py`` has a server of its own.
"""

import os
import random
import shutil
import threading
from pathlib import Path

import pytest

from backup_server import trial
from backup_server.backup_task import hold_task_lock
from backup_server.check import SYNCED_LIST
from backup_server.language import speaking
from backup_server.messages import translated
from backup_server.remote_restore import FETCHED
from backup_server.remote_snapshots import present
from backup_server.trial import Trial
from tests.test_remote_restore import ODD, _ssh, _write, as_root

DAY = "2026-12-26"

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")


class Stores:
    """The two stores of a task, with one snapshot that is the same in both."""

    def __init__(self, root: Path, over_ssh: bool) -> None:
        self.local, self.disk, self.data = root / "local", root / "the store", root / "data"
        self.data.mkdir()
        self.remote = f"me@nas:{self.disk}" if over_ssh else str(self.disk)
        self.here, self.there = self.local / "docs" / DAY, self.disk / "docs" / DAY
        self.sent(DAY)

    def sent(self, *names: str) -> None:
        (self.local / "docs").mkdir(parents=True, exist_ok=True)
        (self.local / "docs" / SYNCED_LIST).write_text(
            f"# destination: {self.remote}/docs\n" + "".join(f"{n}\n" for n in names))

    def fill(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            _write(self.here / name, text)
            _write(self.there / name, text)

    def trial(self, **more) -> Trial:
        return Trial("docs", self.local, self.remote, self.data, **more)

    def run(self, **more) -> dict:
        """A trial, which leaves nothing behind and changes nothing in the stores."""
        before = _tree(self.local), _tree(self.disk)
        status = self.trial(**more).run()
        assert (_tree(self.local), _tree(self.disk)) == before
        assert list(self.data.iterdir()) == []
        with speaking("nl"):
            assert translated(status["message"]) != status["message"]
        return status


def _tree(store: Path) -> dict:
    """All that is in a store, with the times: but for that of the folder of the task, in which
    the files are fetched to a folder of their own."""
    return {str(p): (p.lstat().st_mode, p.lstat().st_mtime_ns if p.parent != store else None,
                     p.read_bytes() if p.is_file() and os.access(p, os.R_OK) else None)
            for p in store.rglob("*")}


@pytest.fixture(params=["here", "over ssh"])
def stores(request, tmp_path, monkeypatch):
    _ssh(tmp_path, monkeypatch)
    stores = Stores(tmp_path, request.param != "here")
    stores.fill({"letter.txt": "a letter", "work/a.txt": "a", "work/deep/b.txt": "b"})
    return stores


@pytest.fixture()
def away(tmp_path, monkeypatch):
    """The remote store over SSH alone."""
    _ssh(tmp_path, monkeypatch)
    stores = Stores(tmp_path, True)
    stores.fill({"letter.txt": "a letter"})
    return stores


# --- what comes back ----------------------------------------------------------------------


def test_files_that_come_back(stores):
    status = stores.run(monthly=True)
    assert status["success"] and status["completed"] and status["monthly"]
    assert sorted(status["paths"]) == ["letter.txt", "work/a.txt", "work/deep/b.txt"]
    assert (status["files"], status["bytes"], status["faults"]) == (3, 10, 0)
    assert status["message"] == f"3 files came back from snapshot {DAY}, all the same as here"


def test_one_file(away):
    assert away.run()["message"] == f"1 file came back from snapshot {DAY}, the same as here"


def test_names_that_are_not_ordinary(stores, monkeypatch):
    monkeypatch.setattr(trial, "MAX_FILES", 50)
    stores.fill({name: "odd" for name in ODD} | {f"in/{name}": "odd" for name in ODD})
    status = stores.run()
    assert status["success"], status["differences"]
    assert status["files"] == 3 + 2 * len(ODD)


def test_what_is_wrong_is_named(stores):
    (stores.there / "letter.txt").write_text("A letter")        # as long, with other content
    (stores.there / "work" / "a.txt").unlink()
    status = stores.run()
    assert not status["success"] and status["completed"] and status["faults"] == 2
    assert status["differences"] == [{"path": "letter.txt", "kind": "different"},
                                     {"path": "work/a.txt", "kind": "missing"}]
    assert status["message"] == (f"Tried 3 files of snapshot {DAY}: 2 differences: 1 different, "
                                 "1 missing")


@pytest.mark.skipif(as_root, reason="root reads everything")
def test_a_file_the_login_may_not_read(stores):
    (stores.there / "letter.txt").chmod(0)
    status = stores.run()
    assert status["differences"] == [{"path": "letter.txt", "kind": "unreadable"}]


def test_a_link_where_a_file_was(stores):
    (stores.there / "letter.txt").unlink()
    (stores.there / "letter.txt").symlink_to(stores.here / "letter.txt")
    assert stores.run()["differences"] == [{"path": "letter.txt", "kind": "different"}]


def test_a_file_without_rights_comes_back(stores):
    """A snapshot keeps the rights of the source; the copy to compare can be read."""
    for side in (stores.here, stores.there):
        (side / "letter.txt").chmod(0o400)
    assert stores.run()["success"]


# --- which files, of which snapshot ----------------------------------------------------------


def test_at_most_twenty_files_and_others_each_time(away):
    away.fill({f"{n}.txt": str(n) for n in range(200)})
    first, second = (away.run(pick=random.Random(seed))["paths"] for seed in (1, 2))
    assert len(first) == len(second) == 20 and set(first) != set(second)


def test_large_files_are_passed_over(away, monkeypatch):
    monkeypatch.setattr(trial, "MAX_BYTES", 1000)
    away.fill({"huge.bin": "h" * 1001, **{f"{n}.bin": "x" * 400 for n in range(5)}})
    status = away.run()
    assert status["success"] and status["bytes"] <= 1000
    assert "huge.bin" not in status["paths"] and len(status["paths"]) in (2, 3)


def test_only_large_files(away, monkeypatch):
    monkeypatch.setattr(trial, "MAX_BYTES", 3)
    status = away.run()
    assert status["nothing"] and status["success"] and "has no file of at most" in status["message"]


def test_each_of_many_files_can_be_picked(away, monkeypatch):
    monkeypatch.setattr(trial, "_POOL", 10)
    away.fill({f"{n}.txt": "x" for n in range(60)})
    seen = {path for seed in range(40) for path in
            away.trial(pick=random.Random(seed))._choose(away.here)[0]}
    assert len(seen) > 55


def test_the_newest_snapshot_that_was_sent_as_it_is(away):
    """That of today was made again here, and the sync did not send it yet."""
    shutil.copytree(away.there, away.there.parent / "2026-12-27")
    _write(away.here.parent / "2026-12-27" / "letter.txt", "made again")
    assert away.run()["snapshot"] == DAY
    away.sent(DAY, "2026-12-27")
    assert away.run()["snapshot"] == "2026-12-27"


def test_nothing_on_the_remote_store_is_no_failure(stores):
    shutil.rmtree(stores.there)
    status = stores.run()
    assert status["success"] and status["nothing"] and status["files"] == 0
    assert "no snapshot of docs on the remote store yet" in status["message"]


def test_nothing_in_common_is_no_failure(stores):
    shutil.rmtree(stores.here)
    status = stores.run()
    assert status["success"] and status["nothing"]
    assert "whole in both stores" in status["message"]


# --- when it does not get that far --------------------------------------------------------------


@pytest.mark.parametrize("before, why", [
    ("echo 'ssh: no route to host' >&2; exit 255", "Could not look on the remote store"),
    ("case $cmd in rsync*) echo 'ssh: gone' >&2; exit 255 ;; esac", "Fetching from the remote"),
])
def test_a_store_that_goes_away(away, tmp_path, monkeypatch, before, why):
    _ssh(tmp_path, monkeypatch, before)
    status = away.run()
    assert not status["success"] and not status["completed"] and why in status["message"]


def test_a_store_that_ssh_would_read_as_an_option(away):
    away.remote = "x@-oProxyCommand=x:/b"
    assert "starts with a dash" in away.run()["message"]


def test_too_little_room(stores, monkeypatch):
    monkeypatch.setattr(trial, "room_free", lambda _folder: 10)
    status = stores.run()
    assert not status["success"] and "too little room" in status["message"]


@pytest.mark.skipif(as_root, reason="root writes everywhere")
def test_a_local_store_that_is_read_only(stores):
    """It fetches to the data folder then."""
    stores.here.parent.chmod(0o555)
    try:
        assert stores.trial().folder == stores.data
        assert stores.run()["success"]
    finally:
        stores.here.parent.chmod(0o755)


def test_a_backup_from_the_command_line_holds_it_off(stores):
    with hold_task_lock(stores.local / "docs"):
        status = stores.run()
    assert not status["success"] and "is going, from the command line" in status["message"]


def test_it_holds_a_backup_off(away, monkeypatch):
    held = []
    look = trial.snapshots

    def while_it_looks(*args):
        with hold_task_lock(away.local / "docs") as got:
            held.append(got)
        return look(*args)

    monkeypatch.setattr(trial, "snapshots", while_it_looks)
    assert away.run()["success"] and held == [False]


def test_stopping_while_it_fetches(away, tmp_path, monkeypatch):
    _ssh(tmp_path, monkeypatch, f"case $cmd in rsync*) touch '{tmp_path}/going'; sleep 30 ;; esac")
    one = away.trial()

    def stop() -> None:
        while not (tmp_path / "going").exists():
            pass
        one.stop()

    thread = threading.Thread(target=stop)
    thread.start()
    status = one.run()
    thread.join()
    assert status["stopped"] and not status["success"] and not status["faults"]
    assert status["dt_end"] - status["dt_start"] < 10
    assert not (one.folder / FETCHED).exists()


def test_an_error_nobody_thought_of(away, monkeypatch):
    def broken(*_args):
        raise RuntimeError("oops")

    monkeypatch.setattr(trial, "synced", broken)
    status = away.run()
    assert not status["success"] and status["message"] == "The trial stopped on an error: oops"


def test_what_a_restart_left_behind_goes(stores):
    folder = stores.trial().folder
    _write(folder / FETCHED / "old.txt", "of the trial before")
    assert stores.trial().run()["success"]
    assert not (folder / FETCHED).exists()


def test_which_paths_are_there(stores):
    paths = ["letter.txt", "gone.txt", "work", "new\nline"]
    assert present(stores.remote, "docs", DAY, paths) == {0, 2}
