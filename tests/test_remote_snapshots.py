"""Looking in the snapshots on the remote store: which there are, what is in a folder, that a path
stays in its snapshot, and why it could not look.

These run the scripts in a folder on this machine and with an ``ssh`` that runs them here;
``test_functional.py`` has a server of its own, with BusyBox.
"""

import os
import shutil
import time

import pytest

from backup_server import pins
from backup_server.remote_snapshots import CannotLook, folder, snapshots
from backup_server.snapshot_entries import NotInSnapshot
from backup_server.stop import Stopped, StopSignal

DAY = "2026-12-26"
ODD = ["-dash", " lead", "trail ", "it's \"q\" $HOME `x`", "*star[1]", "new\nline", "a -> b",
       "back\\#012x", "a:b", "é ü", ".hidden", "..more", "\x85next", "unread x"]

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")


@pytest.fixture()
def disk(tmp_path):
    """The task docs on a store with a space in its name."""
    task = tmp_path / "the store" / "docs"
    for name in ("2026-12-24", "2026-12-25", DAY, ".in-progress-2026-12-27", "logs"):
        (task / name).mkdir(parents=True)
    (task / "2026-12-23").symlink_to(DAY)
    (task / DAY / "sub" / "deep").mkdir(parents=True)
    (task / DAY / "sub" / "deep" / "in.txt").write_text("x")
    return task


@pytest.fixture(params=["here", "over ssh"])
def store(request, disk, tmp_path, monkeypatch):
    """The store, in a folder on this machine and on another one."""
    if request.param == "here":
        return str(disk.parent)
    _ssh(tmp_path, monkeypatch, 'for last; do :; done; exec sh -c "$last"')
    return f"me@nas:{disk.parent}"


def _ssh(tmp_path, monkeypatch, script: str) -> None:
    folder_ = tmp_path / "bin"
    folder_.mkdir()
    (folder_ / "ssh").write_text(f"#!/bin/sh\n{script}\n")
    (folder_ / "ssh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder_}:{os.environ['PATH']}")


# --- the snapshots --------------------------------------------------------------------


def test_the_whole_snapshots_newest_first_and_the_pins(store, disk):
    pins.write(disk, {"2026-12-24": "vóór de \"verhuizing\""})
    found = snapshots(store, "docs")
    assert found.names == [DAY, "2026-12-25", "2026-12-24"]
    assert found.pins == {"2026-12-24": "vóór de \"verhuizing\""}


def test_pins_that_are_damaged_there_hide_no_snapshot(store, disk):
    (disk / pins.FILE).write_text("{oops")
    found = snapshots(store, "docs")
    assert len(found.names) == 3 and found.pins == {}


def test_a_task_that_never_was_sent_has_no_snapshots(store):
    assert snapshots(store, "photos").names == []


# --- a folder ---------------------------------------------------------------------------


def test_every_name_comes_back_as_it_is(store, disk):
    for name in ODD:
        (disk / DAY / name).write_text("12345")
    entries, total = folder(store, "docs", DAY)
    assert total == len(ODD) + 1 and entries[0].name == "sub"
    assert {e.name for e in entries[1:]} == set(ODD)
    assert {(e.kind, e.size, e.readable) for e in entries[1:]} == {("file", 5, True)}


def test_size_time_link_and_other_kinds(store, disk, monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    big = disk / DAY / "big.img"
    with big.open("wb") as file:
        file.truncate(1_234_567_890)
    os.utime(big, (1_700_000_000, 1_700_000_000))
    (disk / DAY / "link").symlink_to("/etc/a -> b")
    os.mkfifo(disk / DAY / "pipe")
    found = {e.name: e for e in folder(store, "docs", DAY)[0]}
    assert (found["big.img"].size, found["big.img"].mtime) == (1_234_567_890, 1_700_000_000)
    assert (found["link"].kind, found["link"].target) == ("link", "/etc/a -> b")
    assert (found["pipe"].kind, found["pipe"].size) == ("other", None)
    assert (found["sub"].kind, found["sub"].size) == ("dir", None)


def test_a_folder_in_a_folder(store):
    assert [e.name for e in folder(store, "docs", DAY, "sub/deep")[0]] == ["in.txt"]


def test_a_large_folder_shows_the_first_and_counts_all(store, disk, monkeypatch):
    monkeypatch.setattr("backup_server.snapshot_entries.MAX_ENTRIES", 2)
    for name in "cab":
        (disk / DAY / "sub" / name).touch()
    entries, total = folder(store, "docs", DAY, "sub")
    assert [e.name for e in entries] == ["deep", "a"] and total == 4


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_what_may_not_be_read_is_marked(store, disk):
    (disk / DAY / "secret").touch(mode=0)
    (disk / DAY / "shut").mkdir(mode=0)
    found = {e.name: e.readable for e in folder(store, "docs", DAY)[0]}
    assert found == {"secret": False, "shut": False, "sub": True}
    with pytest.raises(PermissionError):
        folder(store, "docs", DAY, "shut")


# --- never outside the snapshot --------------------------------------------------------


@pytest.mark.parametrize("snapshot, path", [
    (DAY, ".."), (DAY, "sub/../../2026-12-25"), (DAY, "/etc"), (DAY, "sub//deep"), (DAY, "."),
    (DAY, "nope"), (DAY, "sub/deep/in.txt"), ("2026-12-01", ""), ("logs", ""), ("..", ""),
    (f"{DAY}\n", ""), (f"{DAY}/sub", ""), (".in-progress-2026-12-27", "")])
def test_a_path_that_is_not_in_the_snapshot(store, snapshot, path):
    with pytest.raises(NotInSnapshot):
        folder(store, "docs", snapshot, path)


@pytest.mark.parametrize("to", ["/", "../2026-12-25", "sub", "deep"])
def test_a_link_on_the_way_is_not_followed(store, disk, to):
    (disk / DAY / "link").symlink_to(to)
    (disk / DAY / "sub" / "link").symlink_to(to)
    for path in ("link", "sub/link", "link/deep"):
        with pytest.raises(NotInSnapshot):
            folder(store, "docs", DAY, path)
    with pytest.raises(NotInSnapshot):
        folder(store, "docs", "2026-12-23")    # a snapshot that is a link itself


# --- why not ------------------------------------------------------------------------------


def test_a_store_that_is_not_there(store):
    with pytest.raises(CannotLook, match="/gone cannot be opened"):
        snapshots(f"{store}/gone", "docs")


@pytest.mark.parametrize("script, why", [
    ("echo 'me@nas: Permission denied (publickey).' >&2; exit 255", "Permission denied"),
    ("echo 'ssh: connect to host nas port 22: No route to host' >&2; exit 255", "No route"),
    (f"echo 'snapshot {DAY}'; exit 255", "exit code 255"),
    (f"echo 'snapshot {DAY}'", "closed too early"),
    ("exit 0", "closed too early"),
    ("sleep 30", "no answer within 0.6 seconds")])
def test_a_machine_that_does_not_answer_well(tmp_path, monkeypatch, script, why):
    _ssh(tmp_path, monkeypatch, script)
    started = time.monotonic()
    for look in (lambda: snapshots("me@nas:/b", "docs", timeout=0.6),
                 lambda: folder("me@nas:/b", "docs", DAY, timeout=0.6)):
        with pytest.raises(CannotLook, match=why):
            look()
    assert time.monotonic() - started < 10


def test_a_store_that_ssh_would_read_as_an_option():
    with pytest.raises(CannotLook, match="starts with a dash"):
        snapshots("me@-oProxyCommand=x:/b", "docs")


def test_a_look_can_be_stopped(store):
    stop = StopSignal()
    stop.stop()
    with pytest.raises(Stopped):
        snapshots(store, "docs", stop=stop)
