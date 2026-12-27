"""What counts as a folder on another machine, everywhere the same (#285, #281).

One table of paths, put to each part of Mnemosynce that has to know: the engine, the forms, the
setup, the Machines page, the editor, the sync script and rsync itself, which has the last word.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backup_server import locations
from backup_server.backup_task import BackupTask
from backup_server.check import REMOTE, SOURCE, Check
from backup_server.dumps import source_dir
from backup_server.remote import rsync_place, why_not_used
from backup_server.restore import Restore, target_of
from tests.other_machine import PASSWORD
from web import config_save, ssh_keys
from web.config_text import join_location, split_location
from web.messages import stored
from web.setup_state import remote_locations

SCRIPTS = Path(locations.__file__).parent

# On another machine: the location, its user, its host and its folder there. A command there gets
# the folder without a ~ (``IN_HOME``), and the pages show it as it is written.
REMOTE_ONES = [
    ("me@pc:/srv", "me", "pc", "/srv"),
    ("me@pc:~/x", "me", "pc", "~/x"),
    ("me@pc:~", "me", "pc", "~"),
    ("me@pc:x", "me", "pc", "x"),
    ("me@pc:/a b/c@d:e", "me", "pc", "/a b/c@d:e"),
    ("DOM\\me@nas-2.example.com:/x", "DOM\\me", "nas-2.example.com", "/x"),
    ("me@192.168.1.5:/x", "me", "192.168.1.5", "/x"),
    ("me@corp@pc:/x", "me@corp", "pc", "/x"),      # ssh takes the last @
    ("a b@pc:/x", "a b", "pc", "/x"),
    ("me@pc::mod", "me", "pc", ":mod"),
]
# On this server: rsync takes a path with a slash before the first colon as a local one, and
# without a user Mnemosynce does not log in anywhere
LOCAL_ONES = ["/srv/photos", "photos", "/srv/me@home: photos", "photos/a@b:c", "me@pc/x:y",
              "me@pc", "/srv/12:30", "@pc:/x"]
# On another machine, and its folder is not filled in: the forms show it as such, and the
# engine does not go there
WITHOUT_FOLDER = "me@pc:"
IN_HOME = {"~/x": "x", "~": "."}

remote = pytest.mark.parametrize("location, user, host, path", REMOTE_ONES)
local = pytest.mark.parametrize("location", LOCAL_ONES)


# ---------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------

def _asked(tmp_path, location) -> list[list[str]]:
    """What the engine runs to see whether a location is there."""
    calls = []

    def runner(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    task = BackupTask(task={"name": "t", "dir_source": location}, dir_local=str(tmp_path),
                      dir_remote=location, work_dir=tmp_path, runner=runner)
    task._test_location(location)
    return calls


@remote
def test_the_engine_goes_to_the_other_machine(tmp_path, location, user, host, path):
    calls = _asked(tmp_path, location)
    assert calls and all(f"{user}@{host}" in cmd for cmd in calls)
    folder = IN_HOME.get(path, path)
    assert target_of(location, "a.txt") == (f"{user}@{host}", f"{folder}/a.txt")
    assert source_dir(location) == folder
    assert "-e" in _check(tmp_path, location)._command()


@pytest.mark.parametrize("location", [*LOCAL_ONES, WITHOUT_FOLDER])
def test_the_engine_stays_on_this_server(tmp_path, location):
    assert _asked(tmp_path, location) == []
    assert target_of(location, "a.txt") == (None, f"{location}/a.txt")
    assert source_dir(location) == location
    assert "-e" not in _check(tmp_path, location)._command()


def _check(tmp_path, location) -> Check:
    return Check(task="t", snapshot="2027-01-01", task_dir=tmp_path, against=REMOTE,
                 dir_source="/x", dir_remote=location)


@remote
def test_folders_on_one_machine_are_compared_there(location, user, host, path):
    assert locations.places(f"{location}/in/it", f"other@{host.upper()}:{path}") == ["in/it"]
    assert locations.places(f"{location}/in/it", path) == []


def test_the_home_folder_is_one_place_with_and_without_its_sign():
    assert locations.places("me@pc:~/a/b", "me@pc:a") == ["b"]
    assert locations.places("me@pc:a", "me@pc:~/a/") == [""]
    assert locations.places("me@pc:backup", "me@pc:~") == ["backup"]
    assert locations.store_excludes("me@pc:~", ["me@pc:~/backup", "me@pc:/srv"]) == ["/backup/"]
    for elsewhere in ("~other/a", "/a", "../a", ".."):
        assert locations.places(f"me@pc:{elsewhere}", "me@pc:~") == []


@local
def test_folders_on_this_server_are_compared_here(location, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert locations.places(f"{location}/in/it", location) == ["in/it"]
    assert locations.places(f"{location}/in/it", str(Path(location).absolute())) == ["in/it"]


# ---------------------------------------------------------------------------
# A dash in front, which ssh and rsync read as an option (#298)
# ---------------------------------------------------------------------------

# The third has no user: rsync logs in there all the same
DASHES = ["-x@pc:/srv", "-oProxyCommand=touch made@pc:/srv", "-x:/srv", "me@-x:/srv", "-x@pc:",
          "-photos"]
dash = pytest.mark.parametrize("location", DASHES)


def _refusal(location) -> str:
    return (f"{location} cannot be used: it starts with a dash, or its host does. "
            "Correct it in the configuration.")


def _run(tmp_path, monkeypatch, source, store) -> tuple[list[dict], list[list[str]]]:
    """The steps of a task, and the commands it ran."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "source").mkdir()
    (tmp_path / "local").mkdir()
    before = sorted(tmp_path.rglob("*"))
    calls = []

    def runner(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    task = BackupTask(task={"name": "t", "dir_source": source, "before_backup": "true"},
                      dir_local=str(tmp_path / "local"), dir_remote=store,
                      work_dir=tmp_path / "local", runner=runner)
    steps = task.start()["steps"]
    made = set(tmp_path.rglob("*")) - set(before)
    assert not [path for path in made if path.parent == tmp_path]
    return steps, calls


@dash
def test_a_source_with_a_dash_in_front_is_refused(tmp_path, monkeypatch, location):
    steps, calls = _run(tmp_path, monkeypatch, location, "me@pc:/srv")
    assert calls == []
    assert steps[0]["skip_reason"] == _refusal(location)
    assert not any(step.get("success") for step in steps)


@dash
def test_a_store_with_a_dash_in_front_stops_the_sync_alone(tmp_path, monkeypatch, location):
    steps, calls = _run(tmp_path, monkeypatch, str(tmp_path / "source"), location)
    ran = {step["step"]: step for step in steps}
    assert ran["backup"]["success"] and ran["retention"]["success"]
    assert ran["sync"]["skip_reason"] == _refusal(location)
    assert [Path(cmd[0]).name for cmd in calls] == ["sh", "backup.sh", "delete_old_backups.sh"]


@dash
@pytest.mark.parametrize("against", [REMOTE, SOURCE])
def test_a_check_there_is_refused(tmp_path, location, against):
    def popen(*args, **kwargs):
        raise AssertionError("a program was started")

    (tmp_path / "2027-01-01").mkdir()
    other = "me@pc:/srv"
    status = Check(task="t", snapshot="2027-01-01", task_dir=tmp_path, against=against,
                   dir_source=location if against == SOURCE else other,
                   dir_remote=location if against == REMOTE else other, popen=popen).run()
    assert (status["success"], status["message"]) == (False, _refusal(location))


@dash
def test_a_restore_there_is_refused(tmp_path, location):
    def start(*args, **kwargs):
        raise AssertionError("a program was started")

    place = tmp_path / "a.txt"
    place.write_text("a")
    status = Restore(task="t", snapshot="2027-01-01", path="a.txt", place=place,
                     dir_source=location, runner=start, popen=start).run()
    assert (status["success"], status["message"]) == (False, _refusal(location))


@pytest.mark.parametrize("location", [
    *(one[0] for one in REMOTE_ONES), *LOCAL_ONES, WITHOUT_FOLDER,
    "me-x@pc-1:/srv", "me@pc:-photos", "/srv/-photos", "me@pc:/a@-b:c"])
def test_every_other_location_is_used(location):
    assert why_not_used(location) is None


def test_the_refusal_is_shown_in_the_language_of_the_page(app):
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        assert stored(_refusal("-x@pc:/srv")) == (
            "-x@pc:/srv kan niet gebruikt worden: het begint met een streepje, of de host "
            "erin. Verbeter het in de configuratie.")


# ---------------------------------------------------------------------------
# The web UI
# ---------------------------------------------------------------------------

@remote
def test_the_web_ui_shows_the_other_machine(app, location, user, host, path):
    login = f"{user}@{host}"
    assert split_location(location) == ("remote", login, path)
    assert join_location("remote", login, path) == location
    there = {"user": user, "host": host, "path": path, "target": login}
    assert remote_locations({"dir_backup_remote": location}) == [there]
    assert remote_locations({"tasks": [{"dir_source": f" {location} "}]}) == [there]
    assert config_save.missing_folders({"dir_backup_remote": location,
                                             "tasks": [{"dir_source": location}]}) == []
    store = _store(app, location)
    assert (store["kind"], store["user"], store["host"], store["path"]) == \
        ("remote", user, host, path)


@local
def test_the_web_ui_shows_this_server(app, location):
    assert split_location(location) == ("local", "", location)
    assert remote_locations({"dir_backup_remote": location,
                             "tasks": [{"dir_source": location}]}) == []
    with app.test_request_context():
        assert len(config_save.missing_folders(
            {"dir_backup_remote": location, "tasks": [{"dir_source": location}]})) == 2
    assert _store(app, location)["kind"] == "local"


def test_a_machine_without_a_folder_is_shown_as_not_complete(app):
    assert split_location(WITHOUT_FOLDER) == ("remote", "me@pc", "")
    assert [loc["target"] for loc in remote_locations({"dir_backup_remote": WITHOUT_FOLDER})] \
        == ["me@pc"]
    assert _store(app, WITHOUT_FOLDER)["kind"] == "remote"
    with app.test_request_context():
        assert config_save.missing_folders({"dir_backup_remote": WITHOUT_FOLDER})


def _store(app, location) -> dict:
    import yaml
    Path(app.config["CONFIG_PATH"]).write_text(yaml.dump({"dir_backup_remote": location}))
    with app.test_request_context():
        return ssh_keys.remote_store()


@remote
def test_every_machine_of_the_configuration_can_be_tested(client, pc, location, user, host, path):
    """The Machines page offers the user, host and folder of ``remote_locations``."""
    client.post("/connections/ssh", json={"user": user, "host": host, "path": path})
    assert pc.calls("ssh")[0][-2] == f"{user}@{host}"
    assert client.post("/connections/create-dir", json={
        "user": user, "host": host, "path": path}).status_code == 200
    assert client.post("/connections/copy-key", json={
        "user": user, "host": host, "key": "k", "password": PASSWORD}).status_code == 200


@pytest.mark.parametrize("pasted, path", [
    ("me@pc:/srv", "/srv"), ("me@corp@pc:/x", "/x"), ("/srv/a@b:c", "/srv/a@b:c"),
    ("me@pc:", ""), ("/srv", "/srv")])
def test_a_location_pasted_as_the_folder_leaves_its_folder(client, monkeypatch, pasted, path):
    seen = []
    monkeypatch.setattr("web.routes.connections._test_ssh",
                        lambda user, host, path: seen.append(path) or {"success": False})
    client.post("/connections/ssh", json={"user": "me", "host": "pc", "path": pasted})
    assert seen == [path]


# ---------------------------------------------------------------------------
# rsync and the sync script, which cannot use the module
# ---------------------------------------------------------------------------

def _rsync_logs_in(tmp_path, location) -> bool:
    said = tmp_path / "said"
    shell = tmp_path / "shell"
    shell.write_text(f"#!/bin/sh\necho x > '{said}'\nexit 1\n")
    shell.chmod(0o755)
    subprocess.run(["rsync", "-e", str(shell), "--list-only", "--", f"{location}/"],
                   cwd=tmp_path, capture_output=True, timeout=20, check=False)
    return said.exists()


def _script_logs_in(location) -> bool:
    text = (SCRIPTS / "sync_backup_to_remote.sh").read_text()
    pattern = re.search(r'"\$DIR_TASK_REMOTE" =~ (\S+) ]]', text)[1]
    return subprocess.run(["bash", "-c", f'[[ "$1" =~ {pattern} ]]', "-", location],
                          check=False).returncode == 0


@pytest.mark.skipif(not shutil.which("rsync"), reason="needs rsync")
@pytest.mark.parametrize("location, elsewhere", [
    *((one[0], True) for one in REMOTE_ONES), (WITHOUT_FOLDER, True),
    *((one, False) for one in LOCAL_ONES if not one.startswith("@"))])
def test_rsync_and_the_sync_script_agree(tmp_path, location, elsewhere):
    assert _rsync_logs_in(tmp_path, location) is elsewhere
    assert _script_logs_in(location) is elsewhere


@pytest.mark.parametrize("location, names, place", [
    ("/backups", ("docs", "2027-03-01", ""), "/backups/docs/2027-03-01/"),
    ("/backups/", ("copy.zip",), "/backups/copy.zip"),
    ("/", ("docs",), "/docs"),
    ("me@nas:/backups/", ("",), "me@nas:/backups/"),
    ("me@nas:~/backups", ("docs", ""), "me@nas:backups/docs/"),
])
def test_what_rsync_is_told_of_a_place(location, names, place):
    assert rsync_place(location, *names) == place
