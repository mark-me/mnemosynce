"""The encrypted copy of the settings on the remote store: when it is made, that it arrives whole
or not at all, that the password is nowhere, and what the report says when it fails (#436).

These run the scripts and rsync in folders on this machine, with an ``ssh`` that runs them here;
``test_functional.py`` has a server of its own.
"""

import base64
import json
import logging
import os
import shutil
import sqlite3
import stat
import threading
from pathlib import Path

import pytest
import yaml

import backup_server.main as main_module
from backup_server import export_file, settings_copy
from backup_server.database import LogDB
from backup_server.language import speaking
from backup_server.messages import recognized, translated
from backup_server.settings_copy import FILE, Server, choose, load, make
from backup_server.stop import StopSignal
from backup_server.store_marker import MARKER
from config import key_hosts
from config.version import app_version
from tests.helpers import make_task_status
from web import config_history, scheduler, transfer
from web.settings_copy import sender

PASSWORD = "correct horse battery"
OTHER = "another long password"

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """A light scrypt, a short wait, and no keys of the machine the tests run on."""
    monkeypatch.setattr(export_file, "_KDF", {"name": "scrypt", "n": 2**10, "r": 8, "p": 1})
    monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", ())
    monkeypatch.setattr(settings_copy, "server_name", lambda: "attic")
    monkeypatch.setattr(settings_copy, "STALL_LIMIT", 3)


def _ssh(tmp_path, monkeypatch, before: str = "") -> None:
    """An ``ssh`` that runs the command here. *before* is sh, with the command in ``$cmd``."""
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    (folder / "ssh").write_text(
        "#!/bin/sh\nwhile [ $# -gt 0 ]; do case $1 in\n-o|-F|-l) shift 2 ;;\n-*) shift ;;\n"
        f"*) break ;;\nesac; done\nshift\ncmd=\"$*\"\n{before}\nexec sh -c \"$cmd\"\n")
    (folder / "ssh").chmod(0o755)
    if str(folder) not in os.environ["PATH"]:
        monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")


@pytest.fixture()
def disk(tmp_path):
    """A remote store that was used before, with a space in its name."""
    folder = tmp_path / "the store"
    (folder / "docs").mkdir(parents=True)
    (folder / MARKER).touch()
    return folder


@pytest.fixture(params=["ssh", "folder"])
def store(request, disk, tmp_path, monkeypatch):
    """That store, over SSH and as a folder on this server."""
    _ssh(tmp_path, monkeypatch)
    return f"backup@nas:{disk}" if request.param == "ssh" else str(disk)


def _server(root: Path, **settings) -> Server:
    """The files of a server."""
    (root / "ssh").mkdir(parents=True, exist_ok=True)
    (root / "ssh" / "pc").write_text("PRIVATE KEY")
    (root / "ssh" / "pc.pub").write_text("ssh-ed25519 AAAA")
    (root / "ssh" / "known_hosts").write_text("nas ssh-ed25519 AAAA\n")
    config = root / "backup_config.yml"
    config_history.write_config(config, yaml.dump({"tasks": [{"name": "docs"}], **settings}),
                                "editor")
    with LogDB(root / "log.db"):
        pass
    return Server(config, root / "ssh", root / "log.db")


@pytest.fixture()
def server(tmp_path):
    return _server(tmp_path / "data")


def _open(path: Path, password: str = PASSWORD) -> export_file.Payload:
    return export_file.unpack(export_file.decrypt(path.read_bytes(), password, app_version()))


def _copies(disk: Path) -> list[str]:
    return sorted(p.name for p in disk.iterdir() if p.name not in (MARKER, "docs"))


# --- the copy ---------------------------------------------------------------------------------


def test_without_a_password_there_is_no_copy(server, disk):
    assert make(server, {"dir_backup_remote": str(disk)}) is None
    assert _copies(disk) == [] and not (server.data / FILE).exists()


def test_the_copy_is_an_export_that_the_password_opens(server, store, disk):
    kept = choose(server.data, PASSWORD)
    assert make(server, {"dir_backup_remote": store, "sync_bandwidth_limit": "5M"}) is None
    assert _copies(disk) == [kept.name]
    copy = disk / kept.name
    payload = _open(copy)
    assert payload.manifest["tasks"] == ["docs"] and payload.files["ssh/pc"] == b"PRIVATE KEY"
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600
    now = load(server.data)
    assert (now.store, now.size, now.error) == (store, copy.stat().st_size, None) and now.made


def test_a_new_server_goes_on_with_it(server, store, disk, tmp_path):
    kept = choose(server.data, PASSWORD)
    make(server, {"dir_backup_remote": store})
    new = tmp_path / "new"
    new.mkdir()
    transfer.apply(_open(disk / kept.name), new / "backup_config.yml", new / "ssh", new / "log.db")
    assert (new / "backup_config.yml").read_text() == server.config.read_text()
    assert (new / "ssh" / "pc").read_text() == "PRIVATE KEY"
    # It chooses a password of its own, and has a file of its own
    assert load(new) is None
    assert choose(new, OTHER).name != kept.name


def test_the_copy_before_it_stays(server, store, disk):
    kept = choose(server.data, PASSWORD)
    seen = []
    for _ in range(3):
        make(server, {"dir_backup_remote": store})
        seen.append((disk / kept.name).read_bytes())
    assert _copies(disk) == sorted([kept.name, kept.previous])
    assert (disk / kept.previous).read_bytes() == seen[1] != seen[2]


def test_two_servers_keep_their_own(tmp_path, store, disk):
    one, two = _server(tmp_path / "one"), _server(tmp_path / "two")
    names = {choose(one.data, PASSWORD).name, choose(two.data, OTHER).name}
    for each in (one, two):
        make(each, {"dir_backup_remote": store})
    assert set(_copies(disk)) == names and len(names) == 2


def test_a_new_password_replaces_the_older_copies(server, store, disk):
    first = choose(server.data, PASSWORD)
    for _ in range(2):
        make(server, {"dir_backup_remote": store})
    second = choose(server.data, OTHER, "another name")
    assert second.name == first.name and second.replaces
    make(server, {"dir_backup_remote": store})
    assert _copies(disk) == [first.name] and not load(server.data).replaces
    assert _open(disk / first.name, OTHER)
    make(server, {"dir_backup_remote": store})
    assert _open(disk / first.previous, OTHER)


def test_a_password_chosen_while_a_copy_is_sent(server, disk, monkeypatch):
    """What arrives then is still of the password before."""
    choose(server.data, PASSWORD)
    send = settings_copy._send

    def slow(*args):
        size = send(*args)
        choose(server.data, OTHER)
        return size

    monkeypatch.setattr(settings_copy, "_send", slow)
    make(server, {"dir_backup_remote": str(disk)})
    assert load(server.data).replaces
    monkeypatch.setattr(settings_copy, "_send", send)
    make(server, {"dir_backup_remote": str(disk)})
    assert _open(disk / load(server.data).name, OTHER) and not load(server.data).replaces


# --- when it fails ----------------------------------------------------------------------------


def _fails(server, store, part: str) -> str:
    """Why the copy failed, which is kept, and is known in other languages."""
    before = load(server.data)
    why = make(server, {"dir_backup_remote": store})
    assert part in why and recognized(why)
    with speaking("nl"):
        assert translated(why) != why
    now = load(server.data)
    assert now.error == why and (now.made, now.store) == (before.made, before.store)
    return why


DROPS = {
    "while sending": 'case $cmd in rsync*) head -c 50000 | sh -c "$cmd"; '
                     "echo 'ssh: connection lost' >&2; exit 255 ;; esac",
    "before it gets its name": 'case $cmd in *mnemosynce-*) case $cmd in rsync*) ;; '
                               "*) echo 'ssh: connection lost' >&2; exit 255 ;; esac ;; esac",
    "from the start": "echo 'ssh: connection lost' >&2; exit 255",
}


@pytest.mark.parametrize("drop", DROPS.values(), ids=DROPS)
def test_a_connection_that_drops_leaves_the_copy_before_it(server, disk, tmp_path, monkeypatch,
                                                           drop):
    store = f"backup@nas:{disk}"
    _ssh(tmp_path, monkeypatch)
    (server.ssh_dir / "known_hosts").write_text(os.urandom(200_000).hex())
    kept = choose(server.data, PASSWORD)
    make(server, {"dir_backup_remote": store})
    good = (disk / kept.name).read_bytes()
    _ssh(tmp_path, monkeypatch, drop)
    _fails(server, store, "could not be sent to the remote store")
    assert (disk / kept.name).read_bytes() == good
    _ssh(tmp_path, monkeypatch)
    assert make(server, {"dir_backup_remote": store}) is None
    assert _copies(disk) == sorted([kept.name, kept.previous])      # nothing left of the broken one
    assert (disk / kept.previous).read_bytes() == good
    assert load(server.data).error is None


def test_a_file_that_arrived_in_part_does_not_become_the_copy(server, disk, tmp_path,
                                                              monkeypatch):
    choose(server.data, PASSWORD)
    _ssh(tmp_path, monkeypatch,
         f"case $cmd in rsync*) ;; *) for f in '{disk}'/.mnemosynce-*.part; do "
         '[ -f "$f" ] && echo cut > "$f"; done ;; esac')
    _fails(server, f"backup@nas:{disk}", "only a part of it arrived")
    assert not [name for name in _copies(disk) if not name.startswith(".")]


def test_a_store_without_its_marker_gets_nothing(server, store, disk):
    choose(server.data, PASSWORD)
    (disk / MARKER).unlink()
    _fails(server, store, "its drive may not be mounted")
    assert _copies(disk) == []


def test_a_login_that_says_something_first(server, disk, tmp_path, monkeypatch):
    kept = choose(server.data, PASSWORD)
    _ssh(tmp_path, monkeypatch, "case $cmd in rsync*) ;; *) echo Welcome ;; esac")
    assert make(server, {"dir_backup_remote": f"backup@nas:{disk}"}) is None
    assert _copies(disk) == [kept.name]


def test_a_store_that_ssh_would_read_as_an_option(server):
    choose(server.data, PASSWORD)
    _fails(server, "x@-oProxyCommand=x:/b", "starts with a dash")


def test_a_run_history_that_cannot_be_read(server, disk):
    choose(server.data, PASSWORD)
    server.db.write_bytes(b"not a database, but long enough to be looked at" * 100)
    _fails(server, str(disk), "could not be made")


def test_a_stopped_copy_leaves_the_one_before_it(server, disk):
    kept = choose(server.data, PASSWORD)
    make(server, {"dir_backup_remote": str(disk)})
    good, stop = (disk / kept.name).read_bytes(), StopSignal()
    stop.stop()
    assert make(server, {"dir_backup_remote": str(disk)}, stop) is None
    assert (disk / kept.name).read_bytes() == good and load(server.data).error is None


# --- the password -----------------------------------------------------------------------------


def test_the_password_and_the_key_are_nowhere_else(server, store, disk, tmp_path, caplog):
    """Not in a file, the log or the export; the key is in one file, only for Mnemosynce."""
    caplog.set_level(logging.DEBUG)
    kept = choose(server.data, PASSWORD)
    make(server, {"dir_backup_remote": store})
    make(server, {"dir_backup_remote": "backup@nas:/gone"})
    key = base64.b64encode(kept.key.key).decode()
    payload = _open(disk / kept.name)
    texts = [*payload.files.values(), json.dumps(payload.manifest).encode(),
             caplog.text.encode(), repr(kept).encode(),
             *(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and p.name != FILE)]
    for secret in (PASSWORD.encode(), kept.key.key, key.encode()):
        assert not [text for text in texts if secret in text]
    assert FILE not in "".join(payload.files)
    text = (server.data / FILE).read_text()
    assert key in text and PASSWORD not in text
    assert stat.S_IMODE((server.data / FILE).stat().st_mode) == 0o600


def test_a_short_password_is_refused_and_changes_nothing(server):
    with pytest.raises(export_file.ExportError, match="at least 10 characters") as refused:
        choose(server.data, "short")
    assert recognized(str(refused.value)) and load(server.data) is None


@pytest.mark.parametrize("text", ["", "[]", "{}", '{"key": 1}', "\xff"])
def test_a_file_that_cannot_be_read_is_no_password(server, disk, caplog, text):
    (server.data / FILE).write_text(text, encoding="latin-1")
    assert load(server.data) is None and "choose a recovery password again" in caplog.text
    assert make(server, {"dir_backup_remote": str(disk)}) is None
    assert choose(server.data, PASSWORD) and load(server.data)


def test_the_name_of_the_file(server, monkeypatch):
    name = choose(server.data, PASSWORD, "Mark's NAS / zolder").name
    assert name.startswith("mnemosynce-mark-s-nas-zolder-") and name.endswith(".export")


@pytest.mark.parametrize("host, name", [("attic.home.lan", "attic"), ("3f2a9c0b1d4e", ""),
                                        ("Pi 4", "pi-4")])
def test_the_name_of_a_container_says_nothing(monkeypatch, host, name):
    monkeypatch.undo()
    monkeypatch.setattr("socket.gethostname", lambda: host)
    assert settings_copy.server_name() == name


# --- after a run ------------------------------------------------------------------------------


@pytest.fixture()
def run(server, disk, monkeypatch, tmp_path):
    """Run the engine as the command line does, with a task that does nothing. Gives what the
    report got."""
    told = []
    monkeypatch.chdir(tmp_path)

    class Config:
        DB_PATH, SSH_KEY_DIR = server.db, server.ssh_dir
        SSH_CONFIG_PATH = server.ssh_dir / "ssh_config"

    def task(_config, _backup, _cfg, _db, _none, _progress, stop):
        if stop:
            stop.stop()
        return {**make_task_status("docs", True), "stopped": bool(stop)}

    class Email:
        def __init__(self, **_kwargs):
            pass

        def send_mail(self, no_copy=None, **_kwargs):
            told.append(no_copy)
            return True

    monkeypatch.setattr(main_module, "get_config", Config)
    monkeypatch.setattr(main_module, "_run_task", task)
    monkeypatch.setattr(main_module, "EmailReport", Email)
    config_history.write_config(server.config, yaml.dump({
        "dir_backup_local": str(tmp_path / "local"), "dir_backup_remote": str(disk),
        "email_sender": "a@example.com", "email_report": "a@example.com", "email_admin": "",
        "tasks": [{"name": "docs", "dir_source": str(tmp_path)}]}), "editor")

    def start(stop=None):
        main_module.main(str(server.config), {"GMAIL_PASSWORD": "pw"}, stop=stop)
        return told

    return start


def test_a_run_makes_a_copy_with_itself_in_the_history(run, server, disk):
    kept = choose(server.data, PASSWORD)
    assert run() == [None]
    db = server.data / "from the copy.db"
    db.write_bytes(_open(disk / kept.name).files["log.db"])
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM task_run").fetchone() == (3,)      # one for each step
    conn.close()


def test_a_copy_that_fails_is_in_the_report_and_not_a_failed_run(run, server, disk):
    choose(server.data, PASSWORD)
    (disk / MARKER).unlink()
    (why,) = run()
    assert "its drive may not be mounted" in why
    with LogDB(server.db) as db:
        assert db.get_tasks_last_success()["docs"]


def test_an_error_nobody_thought_of_does_not_end_the_run(run, server, monkeypatch):
    def full(*_args):
        raise OSError(28, "No space left on device")

    choose(server.data, PASSWORD)
    monkeypatch.setattr(settings_copy, "_save", full)
    (why,) = run()
    assert "No space left on device" in why and recognized(why)


def test_a_run_that_is_stopped_makes_no_copy(run, server, disk):
    choose(server.data, PASSWORD)
    run(StopSignal())
    assert _copies(disk) == []


# --- after a change of the configuration ----------------------------------------------------------


@pytest.fixture()
def saved(app, client, disk):
    """The app with a store of its own, as a save in the editor leaves it."""
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": "/backups", "dir_backup_remote": str(disk),
        "tasks": [{"name": "docs", "dir_source": "/docs"}]}))
    return app


def test_a_change_of_the_schedule_makes_a_copy(saved, disk):
    kept = choose(saved.config["DATA_ROOT"], PASSWORD)
    scheduler.save_schedule(saved, {"cron": "0 3 * * *", "enabled": True})
    sender.wait(20)
    assert b"0 3 * * *" in _open(disk / kept.name).files["backup_config.yml"]


def test_a_save_in_the_editor_makes_a_copy(saved, client, disk):
    kept = choose(saved.config["DATA_ROOT"], PASSWORD)
    text = saved.config["CONFIG_PATH"].read_text() + "# a note\n"
    client.post("/config/", data={"raw_yaml": text})
    sender.wait(20)
    assert b"# a note" in _open(disk / kept.name).files["backup_config.yml"]


def test_changes_while_a_copy_is_sent_make_one_more(saved, monkeypatch):
    choose(saved.config["DATA_ROOT"], PASSWORD)
    started, release, made = threading.Event(), threading.Event(), []

    def slow(_server, backup):
        made.append(backup.get("schedule"))
        started.set()
        assert release.wait(10)

    monkeypatch.setattr(settings_copy, "make", slow)
    for minute in range(4):
        scheduler.save_schedule(saved, {"cron": f"{minute} 3 * * *", "enabled": True})
        assert started.wait(10)
    release.set()
    sender.wait(20)
    assert [schedule["cron"] for schedule in made] == ["0 3 * * *", "3 3 * * *"]


def test_without_a_password_a_change_starts_nothing(saved, monkeypatch):
    monkeypatch.setattr(sender, "ask", lambda app: pytest.fail("nothing to send"))
    scheduler.save_schedule(saved, {"cron": "0 3 * * *", "enabled": True})
