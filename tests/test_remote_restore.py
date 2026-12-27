"""Putting a file or folder back from the remote store: what is fetched first, that nothing at the
source changes until all of it is there, the room it takes, stopping, and tidying up (#424).

These run the scripts and rsync in folders on this machine, with an ``ssh`` that runs them here;
``test_functional.py`` has a server of its own.
"""

import logging
import os
import shutil
import threading
from pathlib import Path

import pytest

from backup_server import remote_restore
from backup_server.language import speaking
from backup_server.messages import translated
from backup_server.remote_restore import (
    FETCH,
    FETCHED,
    RemoteRestore,
    fetch_in,
    remove_fetched,
)
from backup_server.remote_snapshots import measure
from backup_server.restore import Count
from backup_server.snapshot_entries import NotInSnapshot

DAY = "2026-12-26"
OLD_TIME = 1_700_000_000
ODD = ["-dash", " lead", "it's \"q\" $HOME `x`", "*star[1]", "new\nline", "a:b", "#note", "é ü",
       os.fsdecode(b"caf\xe9")]

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")
as_root = os.geteuid() == 0


def _write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    os.utime(path, (OLD_TIME, OLD_TIME))


def _ssh(tmp_path, monkeypatch, before: str = "") -> None:
    """An ``ssh`` that runs the command here. *before* is sh, with the command in ``$cmd``."""
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    # rsync gives the host and the command as separate words, Mnemosynce the command as one
    (folder / "ssh").write_text(
        "#!/bin/sh\nwhile [ $# -gt 0 ]; do case $1 in\n-o|-F|-l) shift 2 ;;\n-*) shift ;;\n"
        f"*) break ;;\nesac; done\nshift\ncmd=\"$*\"\n{before}\nexec sh -c \"$cmd\"\n")
    (folder / "ssh").chmod(0o755)
    if str(folder) not in os.environ["PATH"]:
        monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")


@pytest.fixture()
def disk(tmp_path):
    """The snapshot of the task docs on a store with a space in its name."""
    snapshot = tmp_path / "the store" / "docs" / DAY
    _write(snapshot / "letter.txt", "as it was", mode=0o600)
    _write(snapshot / "work" / "a.txt", "a then")
    _write(snapshot / "work" / "sub" / "b.txt", "b then")
    return snapshot


@pytest.fixture()
def source(tmp_path):
    _write(tmp_path / "source" / "letter.txt", "changed since")
    _write(tmp_path / "source" / "work" / "a.txt", "a now, longer")
    _write(tmp_path / "source" / "work" / "extra.txt", "made later")
    return tmp_path / "source"


@pytest.fixture(params=["here", "over ssh"])
def store(request, disk, tmp_path, monkeypatch):
    _ssh(tmp_path, monkeypatch)
    here = str(disk.parent.parent)
    return here if request.param == "here" else f"me@nas:{here}"


@pytest.fixture()
def away(disk, tmp_path, monkeypatch):
    """The store on another machine."""
    _ssh(tmp_path, monkeypatch)
    return f"me@nas:{disk.parent.parent}"


@pytest.fixture()
def room(tmp_path):
    """The folder of the task in the local store, to fetch to."""
    folder = tmp_path / "local" / "docs"
    folder.mkdir(parents=True)
    return folder


def _restore(store, room, source, path, **more) -> RemoteRestore:
    return RemoteRestore(store, room, task="docs", snapshot=DAY, path=path,
                         dir_source=str(source), **more)


def _all(folder: Path) -> dict:
    return {str(p.relative_to(folder)): p.read_text() for p in folder.rglob("*") if p.is_file()}


# --- both steps ------------------------------------------------------------------------


@pytest.mark.parametrize("there", ["", "me@pc:"])
def test_a_file_goes_back_with_its_rights_and_time(store, room, source, there):
    status = _restore(store, room, f"{there}{source}", "letter.txt").run()
    assert status["success"], status["message"]
    back = source / "letter.txt"
    assert (back.read_text(), back.stat().st_mode & 0o777, back.stat().st_mtime) == \
        ("as it was", 0o600, OLD_TIME)
    assert (status["files"], status["stopped"]) == (1, False)
    assert list(room.iterdir()) == []


@pytest.mark.parametrize("there", ["", "me@pc:"])
def test_a_folder_replaces_and_deletes_nothing(store, room, source, there):
    status = _restore(store, room, f"{there}{source}", "work").run()
    assert status["success"], status["message"]
    assert _all(source / "work") == {"a.txt": "a then", "sub/b.txt": "b then",
                                     "extra.txt": "made later"}
    assert list(room.iterdir()) == []


def test_the_current_version_is_kept_beside_it(store, room, source):
    status = _restore(store, room, source, "work", keep=True).run()
    assert status["success"], status["message"]
    assert _all(source / "work") == {"a.txt": "a then", "sub/b.txt": "b then"}
    assert _all(Path(status["aside"])) == {"a.txt": "a now, longer", "extra.txt": "made later"}


def test_a_file_deep_in_a_folder(store, room, source):
    shutil.rmtree(source / "work")
    assert _restore(store, room, source, "work/sub/b.txt").run()["success"]
    assert _all(source / "work") == {"sub/b.txt": "b then"}


@pytest.mark.parametrize("name", ODD)
def test_only_the_file_that_was_asked_for_goes_back(store, disk, room, source, name):
    _write(disk / "odd" / name, "this one")
    _write(disk / "odd" / "star1", "matches the pattern *star[1]")
    status = _restore(store, room, source, f"odd/{name}").run()
    assert status["success"], status["message"]
    assert _all(source / "odd") == {name: "this one"}


class _Watch(logging.Handler):
    """Gives each progress event."""

    def __init__(self, give) -> None:
        super().__init__()
        self.give = give

    def emit(self, record) -> None:
        if event := getattr(record, "progress", None):
            self.give(event)


def test_the_steps_and_their_progress(away, room, source, caplog):
    seen = []
    watch = _Watch(lambda event: seen.append((event["step"], event["event"])))
    logger = logging.getLogger("backup_server")
    logger.addHandler(watch)
    caplog.set_level(logging.INFO, "backup_server")
    try:
        _restore(away, room, source, "work",
                 on_progress=lambda files, size, _name: seen.append((files, size))).run(
                     on_count=seen.append)
    finally:
        logger.removeHandler(watch)
    total = Count(files=2, size=12)
    at = [i for i, one in enumerate(seen) if not (isinstance(one, tuple) and one[0] in range(9))]
    assert [seen[i] for i in at] == [
        (FETCH, "step_start"), total, (FETCH, "step_end"), ("restore", "step_start"), total,
        ("restore", "step_end")]
    assert seen[at[2] - 1] == seen[at[5] - 1] == (2, 12)


def test_a_store_on_this_server_needs_no_room(disk, room, source, monkeypatch):
    monkeypatch.setattr(remote_restore, "room_free", lambda _folder: 0)
    assert _restore(str(disk.parent.parent), room, source, "work").run()["success"]


# --- how much there is ----------------------------------------------------------------


def test_it_is_measured_without_changing_anything(store, disk):
    before = sorted(disk.parent.rglob("*"))
    assert measure(store, "docs", DAY, "work") == ("dir", Count(files=2, size=12))
    assert measure(store, "docs", DAY, "letter.txt") == ("file", Count(files=1, size=9))
    assert sorted(disk.parent.rglob("*")) == before


def test_large_numbers_are_read_whole(store, disk):
    with (disk / "big.img").open("wb") as file:
        file.truncate(1_234_567_890)
    assert measure(store, "docs", DAY, "big.img")[1].size == 1_234_567_890


@pytest.mark.parametrize("path", ["none", "work/none", "link", "way/b.txt", "pipe"])
def test_what_is_not_a_file_or_folder_there_is_not_restored(store, disk, room, source, path):
    (disk / "link").symlink_to("letter.txt")
    (disk / "way").symlink_to("work/sub")
    os.mkfifo(disk / "pipe")
    with pytest.raises(NotInSnapshot):
        measure(store, "docs", DAY, path)
    before = _all(source)
    status = _restore(store, room, source, path).run()
    assert status["message"] == (f"{path} is not in snapshot {DAY} on the remote store. "
                                 "Nothing was changed.")
    assert _all(source) == before


# --- nothing changes until all is there --------------------------------------------------


def _fails(status, source, before, room) -> str:
    assert status["success"] is False
    assert _all(source) == before, "the source changed"
    assert not (room / FETCHED).exists()
    return status["message"]


def test_a_connection_that_drops_while_fetching(away, disk, tmp_path, room, source, monkeypatch):
    (disk / "work" / "big.bin").write_bytes(os.urandom(3_000_000))
    before = _all(source)
    # Only rsync's own connection to the store breaks, after a part of it was sent
    _ssh(tmp_path, monkeypatch,
         'case $cmd in "rsync --server --sender"*) sh -c "$cmd" | head -c 1000000; exit 255;; esac')
    message = _fails(_restore(away, room, source, "work").run(), source, before, room)
    assert message.startswith("Fetching from the remote store stopped with exit code ")
    assert message.endswith("Nothing was changed.")


@pytest.mark.skipif(as_root, reason="root reads everything")
def test_a_file_that_may_not_be_read_there(away, disk, room, source):
    (disk / "work" / "a.txt").chmod(0)
    before = _all(source)
    message = _fails(_restore(away, room, source, "work").run(), source, before, room)
    assert "exit code 23" in message and "Permission denied" in message


@pytest.mark.skipif(as_root, reason="root reads everything")
def test_a_folder_that_may_not_be_read_there(store, disk, room, source):
    (disk / "work" / "sub").chmod(0)
    before = _all(source)
    try:
        status = _restore(store, room, source, "work").run()
    finally:
        (disk / "work" / "sub").chmod(0o755)
    assert _fails(status, source, before, room) == (
        "The remote store does not let Mnemosynce read all of work. Nothing was changed.")


def test_a_store_that_does_not_answer(away, tmp_path, room, source, monkeypatch):
    _ssh(tmp_path, monkeypatch, "echo 'ssh: connect to host nas: No route to host' >&2; exit 255")
    before = _all(source)
    assert _fails(_restore(away, room, source, "work").run(), source, before, room) == (
        "Could not look on the remote store: ssh: connect to host nas: No route to host. "
        "Nothing was changed.")


@pytest.mark.parametrize("bad", ["store", "source"])
def test_a_location_that_looks_like_an_option(disk, room, source, bad):
    places = {"store": str(disk.parent.parent), "source": str(source), bad: "-x@nas:/srv"}
    status = _restore(places["store"], room, places["source"], "work").run()
    assert "cannot be used: it starts with a dash" in status["message"]


@pytest.mark.skipif(as_root, reason="root writes everywhere")
def test_nothing_is_fetched_for_a_source_that_cannot_be_written(away, room, source, monkeypatch):
    monkeypatch.setattr(RemoteRestore, "_fetch", lambda _self: pytest.fail("it was fetched"))
    (source / "work").chmod(0o555)
    try:
        status = _restore(away, room, source, "work").run()
    finally:
        (source / "work").chmod(0o755)
    assert status["message"].startswith(f"Cannot write to {source / 'work'} on this machine")


# --- the room ------------------------------------------------------------------------------


def test_too_little_room_is_told_before_anything_is_fetched(away, room, source, monkeypatch):
    monkeypatch.setattr(RemoteRestore, "_fetch", lambda _self: pytest.fail("it was fetched"))
    monkeypatch.setattr(remote_restore, "room_free", lambda _folder: 8203)
    before = _all(source)
    message = _fails(_restore(away, room, source, "work").run(), source, before, room)
    assert message == (f"There is too little room in {room} to fetch it from the remote store: "
                       "it needs 8.2 kB, and 8.2 kB is free. Nothing was changed.")
    with speaking("nl"):
        assert "8,2 kB" in translated(message) and "te weinig ruimte" in translated(message)


def test_exactly_enough_room_will_do(away, room, source, monkeypatch):
    monkeypatch.setattr(remote_restore, "room_free", lambda _folder: 12 + 2 * 4096)
    assert _restore(away, room, source, "work").run()["success"]


def test_it_fetches_to_the_local_store_or_else_to_the_data_folder(tmp_path, room):
    data, local = tmp_path / "data", tmp_path / "local"
    assert fetch_in(local, "docs", data) == room
    assert fetch_in(local, "new", data) == local / "new"
    assert fetch_in(None, "docs", data) == data
    assert fetch_in(tmp_path / "gone", "docs", data) == data
    if not as_root:
        room.chmod(0o555)
        assert fetch_in(local, "docs", data) == data
        room.chmod(0o755)


def test_a_task_that_is_not_in_the_local_store_leaves_no_folder_there(away, tmp_path, source):
    (tmp_path / "local").mkdir()
    assert _restore(away, tmp_path / "local" / "docs", source, "work").run()["success"]
    assert list((tmp_path / "local").iterdir()) == []


def test_a_folder_that_cannot_be_made(away, tmp_path, source):
    (tmp_path / "local").write_text("a file")
    status = _restore(away, tmp_path / "local" / "docs", source, "work").run()
    assert status["message"].startswith(
        f"Could not make a folder in {tmp_path / 'local' / 'docs'} to fetch to: ")


# --- tidying up ------------------------------------------------------------------------------


def test_what_a_restart_left_is_not_put_back(away, room, source):
    _write(room / FETCHED / "work" / "old.txt", "of another restore")
    (room / FETCHED / "work").chmod(0o555)
    assert _restore(away, room, source, "work").run()["success"]
    assert not (source / "work" / "old.txt").exists()
    assert list(room.iterdir()) == []


def test_removing_leaves_what_a_link_points_to(tmp_path, room):
    _write(tmp_path / "other" / "keep.txt", "x")
    (tmp_path / "other").chmod(0o750)
    (room / FETCHED / "shut").mkdir(parents=True)
    (room / FETCHED / "shut" / "link").symlink_to(tmp_path / "other")
    (room / FETCHED / "shut").chmod(0o555)
    remove_fetched(room)
    assert list(room.iterdir()) == []
    assert (tmp_path / "other" / "keep.txt").exists()
    assert (tmp_path / "other").stat().st_mode & 0o777 == 0o750
    remove_fetched(room)  # nothing there: no error


def test_the_web_app_removes_what_a_restart_left_in_the_data_folder(tmp_path):
    from types import SimpleNamespace

    from web.runs import close_open_restores
    _write(tmp_path / FETCHED / "work" / "old.txt", "x")
    close_open_restores(SimpleNamespace(config={"DB_PATH": str(tmp_path / "log.db")}))
    assert list(tmp_path.iterdir()) == []


# --- stopping ----------------------------------------------------------------------------------


def _stopped(status, source, before, room) -> None:
    assert status["stopped"] is True
    assert _fails(status, source, before, room) == (
        "The restore was stopped before everything was fetched from the remote store. "
        "Nothing was changed.")


@pytest.mark.parametrize("waits_at", ["sh\\ -s*", '"rsync --server --sender"*'])
def test_it_stops_while_it_counts_and_while_it_fetches(away, tmp_path, room, source, monkeypatch,
                                                       waits_at):
    _ssh(tmp_path, monkeypatch,
         f"case $cmd in {waits_at}) touch '{tmp_path}/waits'; exec sleep 60;; esac")
    before = _all(source)
    restore = _restore(away, room, source, "work")
    results = []
    run = threading.Thread(target=lambda: results.append(restore.run()))
    run.start()
    for _ in range(200):
        if (tmp_path / "waits").exists():
            break
        run.join(0.05)
    assert restore.stop() is True
    run.join(10)
    assert not run.is_alive(), "it did not stop"
    _stopped(results[0], source, before, room)


def test_stopped_before_it_starts(away, room, source):
    restore = _restore(away, room, source, "work")
    before = _all(source)
    assert restore.stop() is True
    _stopped(restore.run(), source, before, room)


def test_once_it_puts_back_it_finishes(store, room, source):
    answers = []

    def on_progress(*_how):
        if restore.step == "restore":
            answers.append(restore.stop())

    restore = _restore(store, room, source, "work", on_progress=on_progress)
    status = restore.run()
    assert set(answers) == {False} and status["success"], status["message"]
