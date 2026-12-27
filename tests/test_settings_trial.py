"""Trying the copy of the settings: that it opens with the key that is kept here, what is said when
it does not, and when there is nothing to try (#442)."""

import json
import os
import shutil
import threading

import pytest

from backup_server import settings_copy
from backup_server.language import speaking
from backup_server.messages import translated
from backup_server.settings_copy import FILE, choose, load, make
from backup_server.settings_trial import SettingsTrial
from backup_server.store_marker import MARKER
from tests.test_remote_restore import as_root
from tests.test_settings_copy import (  # noqa: F401 - the fixtures of the copy
    OTHER,
    PASSWORD,
    _server,
    _ssh,
    disk,
    quick,
    server,
    store,
)

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")


@pytest.fixture()
def made(server, store):  # noqa: F811
    """A copy on the remote store."""
    choose(server.data, PASSWORD)
    assert make(server, {"dir_backup_remote": store}) is None
    return load(server.data)


def _try(server, store, **more) -> dict:  # noqa: F811
    """A trial, which changes nothing in the data folder and is told in Dutch as well."""
    before = _contents(server)
    status = SettingsTrial(server.data, store, **more).run()
    assert _contents(server) == before
    with speaking("nl"):
        assert translated(status["message"]) != status["message"]
    return status


def _contents(server) -> dict:  # noqa: F811
    """The files of a server, but for the lock."""
    return {path.name: path.read_bytes() for path in server.data.rglob("*")
            if path.is_file() and path.suffix != ".lock"}


# --- it comes back -----------------------------------------------------------------------


def test_a_copy_that_opens(server, store, disk, made):  # noqa: F811
    before = {path.name: path.stat().st_mtime_ns for path in disk.iterdir()}
    status = _try(server, store, monthly=True)
    assert status["success"] and status["completed"] and status["monthly"]
    assert (status["name"], status["size"]) == (made.name, made.size) and status["created"]
    assert (status["tasks"], status["keys"], status["runs"], status["faults"]) == (1, 1, 0, 0)
    assert status["message"] == ("The copy of the settings came back and opens: 1 task, "
                                 "1 SSH key and 0 runs")
    assert {path.name: path.stat().st_mtime_ns for path in disk.iterdir()} == before


def test_nothing_secret_is_written_down(server, store, made, caplog):  # noqa: F811
    caplog.set_level("DEBUG")
    status = _try(server, store)
    kept = json.loads((server.data / FILE).read_text())
    for secret in ("PRIVATE KEY", PASSWORD, kept["key"]):
        assert secret not in caplog.text + json.dumps(status)


def test_nothing_is_left_in_the_temporary_folder(server, store, made, tmp_path,  # noqa: F811
                                                 monkeypatch):
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path / "tmp"))
    assert _try(server, store)["success"]
    assert not list((tmp_path / "tmp").iterdir())


# --- it does not open ----------------------------------------------------------------------------


@pytest.mark.parametrize("harm", [
    lambda data: data[:-1] + bytes([data[-1] ^ 1]), lambda data: data[:len(data) // 2],
    lambda _data: b"", lambda _data: b"another file",
], ids=["one bit", "half", "nothing", "another"])
def test_a_copy_that_is_damaged(server, store, disk, made, harm):  # noqa: F811
    copy = disk / made.name
    copy.write_bytes(harm(copy.read_bytes()))
    status = _try(server, store)
    assert not status["success"] and status["completed"] and status["faults"] == 1
    assert "does not open: " in status["message"]


def test_the_copy_of_another_password(server, store, disk, made, tmp_path):  # noqa: F811
    """Such as when another file is put in its place."""
    other = _server(tmp_path / "other")
    kept = choose(other.data, OTHER)
    make(other, {"dir_backup_remote": store})
    os.replace(disk / kept.name, disk / made.name)
    status = _try(server, store)
    assert status["faults"] == 1 and "does not open: The password" in status["message"]


def test_a_copy_without_a_task(server, store):  # noqa: F811
    server.config.write_text("tasks: []\n")
    choose(server.data, PASSWORD)
    make(server, {"dir_backup_remote": store})
    status = _try(server, store)
    assert status["faults"] == 1 and "no task in it" in status["message"]


def test_a_copy_that_is_gone(server, store, disk, made):  # noqa: F811
    (disk / made.name).unlink()
    status = _try(server, store)
    assert status["faults"] == 1 and "is missing on the remote store" in status["message"]


# --- nothing to try ---------------------------------------------------------------------------


def _is_nothing(status: dict) -> bool:
    return status["success"] and status["nothing"] and not status["faults"]


def test_without_a_copy_there_is_nothing_to_try(server, store):  # noqa: F811
    assert _is_nothing(_try(server, store))
    choose(server.data, PASSWORD)  # chosen, and no copy was sent yet
    assert _is_nothing(_try(server, store))


def test_another_remote_store_has_no_copy_yet(server, store, made, tmp_path):  # noqa: F811
    assert _is_nothing(_try(server, str(tmp_path / "a new store")))


def test_a_new_password_needs_a_new_copy(server, store, made):  # noqa: F811
    choose(server.data, OTHER)
    status = _try(server, store)
    assert _is_nothing(status) and "before this one" in status["message"]
    make(server, {"dir_backup_remote": store})
    status = _try(server, store)
    assert status["success"] and not status["nothing"]


# --- it cannot be tried ---------------------------------------------------------------------------


def test_a_store_that_is_not_mounted(server, store, disk, made):  # noqa: F811
    shutil.rmtree(disk)
    disk.mkdir()
    status = _try(server, store)
    assert not status["completed"] and f"the file {MARKER} is not there" in status["message"]


@pytest.mark.skipif(as_root, reason="root reads everything")
def test_a_copy_the_login_may_not_read(server, store, disk, made):  # noqa: F811
    (disk / made.name).chmod(0)
    status = _try(server, store)
    assert not status["completed"] and "the login may not read there" in status["message"]


@pytest.fixture()
def away(server, disk, tmp_path, monkeypatch):  # noqa: F811
    """A copy on a store over SSH."""
    _ssh(tmp_path, monkeypatch)
    address = f"backup@nas:{disk}"
    choose(server.data, PASSWORD)
    make(server, {"dir_backup_remote": address})
    return address


@pytest.mark.parametrize("before, why", [
    ("echo 'ssh: no route to host' >&2; exit 255", "Could not look on the remote store: ssh: no "),
    ("case $cmd in rsync*) echo 'ssh: gone' >&2; exit 255 ;; esac",
     "could not be fetched from the remote store: "),
])
def test_a_store_that_goes_away(server, away, tmp_path, monkeypatch, before, why):  # noqa: F811
    _ssh(tmp_path, monkeypatch, before)
    status = _try(server, away)
    assert not status["success"] and not status["completed"] and why in status["message"]


def test_a_login_that_says_something_first(server, away, tmp_path, monkeypatch):  # noqa: F811
    _ssh(tmp_path, monkeypatch, "case $cmd in sh*) echo 'Welcome to the NAS' ;; esac")
    assert _try(server, away)["success"]


def test_it_waits_for_a_copy_that_is_sent(server, away):  # noqa: F811
    with settings_copy.one_at_a_time(server.data, "send"):
        one = SettingsTrial(server.data, away)
        thread = threading.Thread(target=one.run)
        thread.start()
        thread.join(0.3)
        assert thread.is_alive() and one.status["name"] is None
    thread.join(10)
    assert one.status["success"]


def test_stopping_while_it_fetches(server, away, tmp_path, monkeypatch):  # noqa: F811
    _ssh(tmp_path, monkeypatch, f"case $cmd in rsync*) touch '{tmp_path}/going'; sleep 30 ;; esac")
    one = SettingsTrial(server.data, away)

    def stop() -> None:
        while not (tmp_path / "going").exists():
            pass
        one.stop()

    thread = threading.Thread(target=stop)
    thread.start()
    status = one.run()
    thread.join()
    assert status["stopped"] and not status["faults"]
    assert status["dt_end"] - status["dt_start"] < 10
