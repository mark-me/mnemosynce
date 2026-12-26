"""What the four SSH actions of the Connections page and the setup wizard do (#284).

Testing a connection, trusting a host key, installing a key and making a folder, against a
machine that really runs what it is asked to (``other_machine.py``). They look at the answer
and at what is there afterwards, so they stay as they are when the code behind it moves.
"""

import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from tests.other_machine import HOST_KEY, PASSWORD
from web import setup_state

KEY = "ssh-ed25519 AAAANEW mnemosynce@server"
LOGIN = {"user": "me", "host": "pc"}
ACTIONS = ("ssh", "trust-host-key", "copy-key", "create-dir")

needs_ssh_keygen = pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="needs ssh-keygen")


@pytest.fixture
def ask(client, pc):
    """Ask an action something: its status code and its answer."""
    def ask(action, **data):
        response = client.post(f"/connections/{action}", json=data)
        return response.status_code, response.get_json()
    return ask


@pytest.fixture
def known_hosts(app):
    return Path(app.config["DATA_ROOT"]) / "ssh" / "known_hosts"


@pytest.fixture
def trusted(known_hosts):
    known_hosts.parent.mkdir(parents=True, exist_ok=True)
    known_hosts.write_text(f"pc {HOST_KEY}\n")


@pytest.fixture
def run_fails(monkeypatch):
    """Let a program fail before it answers: with a time-out, or as it is not installed."""
    def fail(program, error):
        run = subprocess.run

        def failing(cmd, **kwargs):
            if cmd[0] != program:
                return run(cmd, **kwargs)
            if error is subprocess.TimeoutExpired:
                raise error(cmd, kwargs["timeout"])     # it has a limit
            raise error(program)
        monkeypatch.setattr(subprocess, "run", failing)
    return fail


def _steps(answer) -> list[bool]:
    return [step["ok"] for step in answer["steps"]]


# ---------------------------------------------------------------------------
# All four
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("action, sent", [
    ("ssh", {}), ("ssh", {"user": "me"}), ("ssh", {"host": "pc"}),
    ("ssh", {"user": " ", "host": "pc"}),
    ("trust-host-key", {}), ("trust-host-key", {"host": " "}),
    ("copy-key", {**LOGIN, "password": PASSWORD}), ("copy-key", {"key": KEY, "password": PASSWORD}),
    ("copy-key", {**LOGIN, "key": KEY}),
    ("create-dir", LOGIN), ("create-dir", {"path": "/srv/x"}),
])
def test_what_is_missing_is_told_and_nothing_runs(ask, pc, action, sent):
    code, answer = ask(action, **sent)
    assert (code, answer["success"]) == (400, False)
    assert answer.get("detail") or answer.get("error")
    assert not any(pc.calls(program) for program in ("ping", "ssh", "ssh-keyscan", "sshpass"))


BAD = {"user": ["-oProxyCommand=touch", "-F", "a/b", "me:pc"],
       "host": ["-oProxyCommand=touch", "-F", "a b", "a\tb", "a/b", "me@pc"]}


@pytest.mark.parametrize("action, field, bad", [
    (action, field, bad) for action in ACTIONS for field in ("user", "host") for bad in BAD[field]
    if (action, field) != ("trust-host-key", "user")])
def test_a_user_or_host_that_is_none_is_told_and_nothing_runs(ask, pc, action, field, bad):
    """A dash in front would make it an option of ssh, ssh-keyscan or ping."""
    sent = {**LOGIN, "path": "/srv", "key": KEY, "password": PASSWORD, field: bad}
    code, answer = ask(action, **sent)
    assert (code, answer["success"]) == (400, False)
    assert f"'{bad}' is not" in (answer.get("detail") or answer["error"])
    assert not any(pc.calls(program) for program in ("ping", "ssh", "ssh-keyscan", "sshpass"))


@pytest.mark.parametrize("user, host", [
    ("DOMAIN\\me", "pc"), ("me.too+x_1", "nas-2.example.com"), ("me", "192.168.1.5"),
    ("me", "fe80::1%eth0"), ("mé", "my_nas"), ("me@corp", "pc"), ("Jo Doe", "pc")])
def test_every_name_the_configuration_takes_can_be_used(ask, pc, user, host):
    ask("ssh", user=user, host=host)
    assert pc.calls("ssh")[0][-2] == f"{user}@{host}"
    assert ask("trust-host-key", host=host)[1]["success"]


@pytest.mark.parametrize("action", ACTIONS)
def test_a_body_that_is_not_json_counts_as_empty(client, pc, action):
    response = client.post(f"/connections/{action}", data="{", content_type="application/json")
    assert response.status_code == 400 and response.get_json()["success"] is False


@pytest.mark.parametrize("action", ACTIONS)
def test_only_with_a_login(app, pc, action):
    app.config["APP_ENV"] = "production"
    response = app.test_client().post(f"/connections/{action}", json={**LOGIN, "path": "/x"})
    assert response.status_code == 302 and "/login" in response.headers["Location"]
    assert not pc.calls("ssh") and not pc.calls("ssh-keyscan")


# ---------------------------------------------------------------------------
# Testing a connection
# ---------------------------------------------------------------------------

def test_a_connection_that_works_counts_as_tested(app, ask, pc):
    """It counts when the configuration has the login; the dashboard looks at this."""
    (pc.home / "photos").mkdir()
    assert not ask("ssh", **LOGIN)[1]["tested"]
    Path(app.config["CONFIG_PATH"]).write_text("dir_backup_remote: me@pc:/srv/backup\n")
    code, answer = ask("ssh", **LOGIN, path=str(pc.home / "photos"))
    assert (code, answer["success"], answer["tested"]) == (200, True, True)
    assert _steps(answer) == [True, True, True]
    assert "me@pc" in setup_state.tested_hosts(app)


def test_without_a_folder_it_tests_the_login_only(ask, pc):
    _, answer = ask("ssh", user=" me ", host=" pc ", path=" ")
    assert answer["success"] and _steps(answer) == [True, True]
    assert len(pc.calls("ssh")) == 1


def test_a_login_that_is_refused_ends_the_test(app, ask, pc):
    pc.set(any_key=False)
    code, answer = ask("ssh", **LOGIN, path="/srv")
    assert (code, answer["success"], answer["tested"]) == (200, False, False)
    assert _steps(answer) == [True, False] and answer["steps"][1]["detail"]
    assert "me@pc" not in setup_state.tested_hosts(app)


def test_a_machine_that_is_off(ask, pc):
    pc.set(on=False)
    _, answer = ask("ssh", **LOGIN, path="/srv")
    assert not answer["success"] and _steps(answer) == [False, False]
    assert answer["steps"][0]["warning"] and "No answer to ping" in answer["steps"][1]["detail"]


def test_no_step_waits_for_ever(ask, pc):
    """ssh gives up by itself, and never asks for a password; ping waits a few seconds."""
    ask("ssh", **LOGIN, path="/srv")
    for call in pc.calls("ssh"):
        assert "ConnectTimeout=5" in call and "BatchMode=yes" in call
    assert pc.calls("ping") == [["-c", "1", "-W", "3", "pc"]]


@pytest.mark.parametrize("name", ["not there", "it's; touch oops", "$(touch oops)"])
def test_a_folder_that_is_missing_can_be_made(ask, pc, name):
    folder = pc.home / name
    _, answer = ask("ssh", **LOGIN, path=str(folder))
    assert not answer["success"] and _steps(answer) == [True, True, False]
    missing = answer["steps"][2]["missing_dir"]
    assert missing == str(folder)

    code, made = ask("create-dir", **LOGIN, path=missing)
    assert (code, made["success"]) == (200, True) and str(folder) in made["detail"]
    assert folder.is_dir() and not (pc.home / "oops").exists()
    assert ask("ssh", **LOGIN, path=missing)[1]["success"]


def test_a_test_that_passed_and_cannot_be_kept(ask, monkeypatch):
    def full(target):
        raise OSError("disk full")
    monkeypatch.setattr("web.routes.connections.mark_connection_tested", full)
    _, answer = ask("ssh", **LOGIN)
    assert answer["success"] and not answer["tested"] and _steps(answer) == [True, True, False]
    assert "disk full" not in str(answer)


# ---------------------------------------------------------------------------
# Trusting a host key
# ---------------------------------------------------------------------------

@needs_ssh_keygen
def test_a_host_key_is_trusted_once(ask, pc, known_hosts):
    known_hosts.parent.mkdir(parents=True, exist_ok=True)
    known_hosts.write_text(f"nas {HOST_KEY}\n")
    code, first = ask("trust-host-key", host=" pc ")
    assert (code, first["success"], first["host"]) == (200, True, "pc")
    assert known_hosts.read_text() == f"nas {HOST_KEY}\npc {HOST_KEY}\n"

    _, again = ask("trust-host-key", host="pc")
    assert again["success"] and "already" in again["detail"]
    assert known_hosts.read_text().count("pc ") == 1
    assert pc.calls("ssh-keyscan") == [["-H", "-T", "5", "pc"]]     # hashed, and it gives up


def test_the_first_host_key_makes_the_file(ask, known_hosts):
    known_hosts.unlink(missing_ok=True)
    assert ask("trust-host-key", host="pc")[1]["success"]
    assert known_hosts.read_text() == f"pc {HOST_KEY}\n"


def test_a_machine_without_an_answer_is_not_trusted(ask, pc, known_hosts):
    known_hosts.unlink(missing_ok=True)
    pc.set(on=False)
    code, answer = ask("trust-host-key", host="pc")
    assert (code, answer["success"], answer["host"]) == (200, False, "pc")
    assert "No host key found" in answer["detail"] and not known_hosts.exists()


def test_a_host_key_that_cannot_be_written(ask, known_hosts):
    known_hosts.unlink(missing_ok=True)
    known_hosts.mkdir(parents=True)
    _, answer = ask("trust-host-key", host="pc")
    assert not answer["success"] and str(known_hosts) not in answer["detail"]


# ---------------------------------------------------------------------------
# Installing a key
# ---------------------------------------------------------------------------

def _install(ask, **changed):
    return ask("copy-key", **{**LOGIN, "key": KEY, "password": PASSWORD, **changed})


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_a_key_is_installed_and_then_logs_in(ask, pc):
    pc.set(any_key=False, key=KEY)
    assert not ask("ssh", **LOGIN)[1]["success"]

    code, answer = _install(ask)
    assert (code, answer["success"]) == (200, True) and "me@pc" in answer["detail"]
    assert pc.keys.read_text() == KEY + "\n"
    assert stat.S_IMODE(pc.keys.stat().st_mode) == 0o600
    assert stat.S_IMODE(pc.keys.parent.stat().st_mode) == 0o700
    assert ask("ssh", **LOGIN)[1]["success"]


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_a_key_joins_the_others_once(ask, pc):
    pc.keys.parent.mkdir()
    pc.keys.write_text("ssh-ed25519 AAAAOLD other@pc\n")
    key = "ssh-ed25519 AAAANEW it's $(touch oops)"
    for _ in range(2):
        assert _install(ask, key=key)[1]["success"]
    assert pc.keys.read_text() == f"ssh-ed25519 AAAAOLD other@pc\n{key}\n"
    assert not (pc.home / "oops").exists()


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_the_password_is_not_in_the_command_nor_in_the_answer(ask, pc, caplog):
    with caplog.at_level("DEBUG"):
        _, good = _install(ask)
        _, refused = _install(ask, password="not the password")
    assert good["success"] and not refused["success"]
    calls = str(pc.calls("sshpass") + pc.calls("ssh"))
    for password in (PASSWORD, "not the password"):
        assert password not in calls + str(good) + str(refused) + caplog.text


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_a_wrong_password_installs_nothing(ask, pc):
    code, answer = _install(ask, password="wrong")
    assert (code, answer["success"]) == (200, False) and "Permission denied" in answer["detail"]
    assert not pc.keys.exists()


@needs_ssh_keygen
@pytest.mark.parametrize("known", [None, f"nas {HOST_KEY}\n"])
def test_no_password_goes_to_a_machine_that_is_not_trusted(ask, pc, known_hosts, known):
    known_hosts.unlink(missing_ok=True)
    if known:
        known_hosts.parent.mkdir(parents=True, exist_ok=True)
        known_hosts.write_text(known)
    _, answer = _install(ask)
    assert not answer["success"] and "not yet trusted" in answer["detail"]
    assert not pc.calls("sshpass")


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_a_host_key_that_changed_is_refused(ask, pc, known_hosts):
    """ssh itself checks the host key, against the keys trusted in the web UI."""
    _install(ask)
    call = pc.calls("ssh")[-1]
    assert "StrictHostKeyChecking=yes" in call and f"UserKnownHostsFile={known_hosts}" in call


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
@pytest.mark.parametrize("error, told", [
    (subprocess.TimeoutExpired, "took too long"), (FileNotFoundError, "sshpass is not installed")])
def test_a_key_that_cannot_be_sent(ask, run_fails, error, told):
    run_fails("sshpass", error)
    code, answer = _install(ask)
    assert (code, answer["success"]) == (200, False) and told in answer["detail"]


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_a_key_after_a_file_without_a_last_line_end(ask, pc):
    pc.keys.parent.mkdir()
    pc.keys.write_text("ssh-ed25519 AAAAOLD other@pc")
    assert _install(ask)[1]["success"]
    assert pc.keys.read_text() == f"ssh-ed25519 AAAAOLD other@pc\n{KEY}\n"


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
@pytest.mark.parametrize("there, after", [
    ("", KEY + "\n"),                       # an empty file gets no empty line
    (KEY, KEY),                             # there already, on the last line
    (f"old other@pc{KEY}", f"old other@pc{KEY}\n{KEY}\n"),    # what went wrong before is put right
    (r"ssh-ed25519 AAAAOLD a\nb" + "\n", r"ssh-ed25519 AAAAOLD a\nb" + f"\n{KEY}\n"),
])
def test_what_is_in_the_file_stays(ask, pc, there, after):
    pc.keys.parent.mkdir()
    pc.keys.write_text(there)
    assert _install(ask)[1]["success"]
    assert pc.keys.read_text() == after


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_the_command_is_one_line(ask, pc):
    """The login's own shell reads it first, and csh takes no line end between quotes."""
    assert _install(ask)[1]["success"]
    assert "\n" not in pc.calls("ssh")[-1][-1]


@needs_ssh_keygen
@pytest.mark.usefixtures("trusted")
def test_a_file_that_cannot_be_written_is_told(ask, pc):
    pc.keys.mkdir(parents=True)
    assert not _install(ask)[1]["success"]


# ---------------------------------------------------------------------------
# Making a folder
# ---------------------------------------------------------------------------

def test_a_folder_is_made_with_those_above_it(ask, pc):
    for _ in range(2):          # one that is there is fine
        _, answer = ask("create-dir", **LOGIN, path=str(pc.home / "a" / "b c"))
        assert answer["success"]
    assert (pc.home / "a" / "b c").is_dir()


def test_a_folder_the_machine_refuses(ask, pc):
    (pc.home / "file").write_text("")
    code, answer = ask("create-dir", **LOGIN, path=str(pc.home / "file" / "x"))
    assert (code, answer["success"]) == (200, False) and "mkdir" in answer["detail"]


def test_a_folder_on_a_machine_that_is_off_or_refuses_the_login(ask, pc):
    pc.set(any_key=False)
    assert "Permission denied" in ask("create-dir", **LOGIN, path="/x")[1]["detail"]
    pc.set(on=False)
    _, answer = ask("create-dir", **LOGIN, path="/x")
    assert not answer["success"] and "timed out" in answer["detail"]


def test_a_folder_that_takes_too_long(ask, run_fails):
    run_fails("ssh", subprocess.TimeoutExpired)
    code, answer = ask("create-dir", **LOGIN, path="/x")
    assert (code, answer["success"]) == (200, False) and "took too long" in answer["detail"]


@pytest.mark.parametrize("written, there", [
    ("~/my photos", "my photos"), ("~", "."), ("photos", "photos")])
def test_a_folder_in_the_home_folder(ask, pc, written, there):
    """It is made and found where the backup looks: in the home folder, not in one named ~."""
    if there != ".":
        assert not ask("ssh", **LOGIN, path=written)[1]["success"]
        assert ask("create-dir", **LOGIN, path=written)[1]["success"]
    assert ask("ssh", **LOGIN, path=written)[1]["success"]
    assert (pc.home / there).is_dir() and not (pc.home / "~").exists()
