"""The engine from start to end, with the real scripts, rsync and ssh.

The tests over SSH start an SSH server with rsync in a container, from the base image of
Mnemosynce's own Dockerfile, and run whole tasks against it: a remote source with a command
before the backup, and a remote store, as the app runs them, through an SSH config with a key
and a known_hosts file. The server does not answer ping, as Windows with its default firewall
does not: SSH decides whether a host can be reached. They need Docker, ping, ssh, ssh-keygen,
ssh-keyscan and rsync, and are skipped without them; with MNEMOSYNCE_FUNCTIONAL_REQUIRED=1, as in
CI, they fail instead.

    uv run --extra dev pytest -v -m functional
"""

import os
import shlex
import shutil
import sqlite3
import subprocess
import time
import uuid
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

from backup_server import export_file, remote_snapshots, settings_copy
from backup_server.backup_task import BackupTask
from backup_server.check import ADDED, DIFFERENT, REMOTE, SOURCE, Check
from backup_server.database import LogDB
from backup_server.dumps import sqlite_copies
from backup_server.look import look
from backup_server.remote_download import Download
from backup_server.remote_restore import RemoteRestore, fetch_in
from backup_server.restore import Restore
from backup_server.settings_trial import SettingsTrial
from backup_server.snapshot_entries import NotInSnapshot
from backup_server.stop import StopSignal
from backup_server.store_marker import MARKER
from backup_server.trial import Trial
from config.version import app_version

pytestmark = pytest.mark.functional

ROOT = Path(__file__).parent.parent
TOOLS = ("docker", "ping", "ssh", "ssh-keygen", "ssh-keyscan", "rsync")
USER = "backup"

# Runs as the container's command: sshd with rsync, and a user that logs in with the key only
SERVER_SETUP = f"""
set -e
apk add --no-cache openssh-server rsync >/dev/null
ssh-keygen -A >/dev/null
adduser -D -s /bin/sh {USER}
echo '{USER}:*' | chpasswd -e
mkdir -p /home/{USER}/.ssh /data /store
cp /tmp/key.pub /home/{USER}/.ssh/authorized_keys
chmod 700 /home/{USER}/.ssh
chmod 600 /home/{USER}/.ssh/authorized_keys
chown -R {USER} /home/{USER}/.ssh /data /store
exec /usr/sbin/sshd -D -e -o PasswordAuthentication=no
"""


def _unavailable(reason: str):
    if os.environ.get("MNEMOSYNCE_FUNCTIONAL_REQUIRED") == "1":
        pytest.fail(f"Functional tests are required, but {reason}")
    pytest.skip(reason)


def _base_image() -> str:
    for line in (ROOT / "docker" / "Dockerfile").read_text().splitlines():
        if line.startswith("FROM "):
            return line.split()[1]
    raise AssertionError("docker/Dockerfile has no FROM line")


class SshServer:
    """The running container: its address, and the SSH config that reaches it."""

    def __init__(self, name: str, ip: str, ssh_config: Path):
        self.name = name
        self.ip = ip
        self.ssh_config = ssh_config

    def location(self, path: str) -> str:
        return f"{USER}@{self.ip}:{path}"

    def sh(self, script: str) -> str:
        """Run *script* in the container as the backup user, and return its output."""
        result = subprocess.run(
            ["docker", "exec", "-u", USER, self.name, "sh", "-c", script],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        return result.stdout


@pytest.fixture(scope="module")
def ssh_server(tmp_path_factory):
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if missing:
        _unavailable(f"{', '.join(missing)} not found")
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        _unavailable("Docker is not running, or not reachable for this user")

    keys = tmp_path_factory.mktemp("ssh")
    key = keys / "id_ed25519"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True
    )
    name = f"mnemosynce-functional-{uuid.uuid4().hex[:8]}"
    started = subprocess.run(
        [
            "docker", "run", "-d", "--rm", "--name", name,
            # A host that drops ping, as Windows does with its default firewall
            "--sysctl", "net.ipv4.icmp_echo_ignore_all=1",
            "-v", f"{key}.pub:/tmp/key.pub:ro",
            _base_image(), "sh", "-c", SERVER_SETUP,
        ],
        capture_output=True,
        text=True,
    )
    if started.returncode != 0:
        _unavailable(f"the SSH server container did not start: {started.stderr.strip()}")
    try:
        ip = subprocess.run(
            ["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
             name],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        known_hosts = keys / "known_hosts"
        for _ in range(120):  # installing the packages takes a while
            scan = subprocess.run(
                ["ssh-keyscan", "-T", "2", ip], capture_output=True, text=True
            )
            if scan.stdout.strip():
                known_hosts.write_text(scan.stdout)
                break
            time.sleep(1)
        else:
            logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
            pytest.fail(f"The SSH server did not come up:\n{logs.stdout}{logs.stderr}")
        ssh_config = keys / "ssh_config"
        ssh_config.write_text(
            f"Host {ip}\n"
            f"    IdentityFile {key}\n"
            "    IdentitiesOnly yes\n"
            f"    UserKnownHostsFile {known_hosts}\n"
            "    StrictHostKeyChecking yes\n"
        )
        yield SshServer(name, ip, ssh_config)
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def _run_task(
    server: SshServer, tmp_path: Path, task: dict, dir_remote: str = "", **kwargs
) -> dict:
    # The task's folder in the local store, as the app has it: backup.sh reads there what the
    # task leaves out
    work = tmp_path / "local" / task["name"]
    work.mkdir(parents=True, exist_ok=True)
    return BackupTask(
        task=task,
        dir_local=str(tmp_path / "local"),
        dir_remote=dir_remote or server.location("/store"),
        work_dir=work,
        ssh_config_file=server.ssh_config,
        **kwargs,
    ).start()


def test_the_server_does_not_answer_ping(ssh_server):
    """What the other tests over SSH rely on: the host drops ping."""
    ping = subprocess.run(["ping", "-c", "1", "-W", "2", ssh_server.ip], capture_output=True)
    assert ping.returncode != 0


def test_a_store_that_is_off_fails_within_the_time_limit(ssh_server, tmp_path):
    """No answer to ping or SSH: the sync is skipped after the connect time limit,
    with a reason that names both."""
    name = f"off-{tmp_path.name}"
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.txt").write_text("a\n")
    # TEST-NET-1 (RFC 5737): an address nothing answers on
    begin = time.monotonic()
    status = _run_task(ssh_server, tmp_path, {"name": name, "dir_source": str(source)},
                       dir_remote=f"{USER}@192.0.2.1:/store")
    took = time.monotonic() - begin

    # The backup made a snapshot, so its space is counted, also when the sync failed
    assert _steps(status) == {"backup": True, "retention": True, "sync": False, "space": True}
    sync = next(s for s in status["steps"] if s["step"] == "sync")
    assert sync["skip_reason"].startswith(
        "Cannot reach host '192.0.2.1': no answer to ping and no SSH connection as 'backup'"
    ), sync["skip_reason"]
    assert took < 30, took  # ConnectTimeout=10, and a ping of at most 3 s
    assert "space_remote" not in status  # no sync, so nothing new to count there


def _steps(status: dict) -> dict:
    return {step["step"]: step["success"] for step in status["steps"]}


def _remote_entries(server: SshServer, task: str) -> list[str]:
    return sorted(server.sh(f"ls -A /store/{task}").split())


def _today() -> str:
    return date.today().isoformat()


# --- a local backup, without SSH ----------------------------------------------


def test_backup_creates_files_in_destination(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    (src / "document.txt").write_text("important data")
    dst = tmp_path / "destination"
    dst.mkdir()

    task = BackupTask(
        task={"name": f"local-{tmp_path.name}", "dir_source": str(src), "excludes": []},
        dir_local=str(dst),
        dir_remote="user@host:/remote",  # unreachable: only the backup step is checked
        work_dir=tmp_path,
    )
    status = task.start()

    assert status["steps"][0]["step"] == "backup"
    assert status["steps"][0]["success"] is True
    assert len(list(dst.rglob("document.txt"))) == 1


# --- whole tasks over SSH -----------------------------------------------------


def test_a_list_of_dumps_runs_in_order_on_the_source(ssh_server, tmp_path):
    """#322: over SSH, up to the first that fails, which is named."""
    name = f"dumps-{tmp_path.name}"
    source = f"/data/{name}"
    make = "import sqlite3, sys; sqlite3.connect(sys.argv[1]).execute('CREATE TABLE t (a)')"
    ssh_server.sh(f"mkdir -p {source}/notes {source}/shop && for f in notes/notes.db shop/shop.db; "
                  f'do python3 -c "{make}" {source}/$f; done')
    task = {
        "name": name,
        "dir_source": ssh_server.location(source),
        "before_backup": [
            {"sqlite": {"file": f"{source}/notes/notes.db"}},
            f"ls {source}/dumps > {source}/then.txt",
            {"sqlite": {"file": f"{source}/shop/shop.db"}},
        ],
    }
    status = _run_task(ssh_server, tmp_path, task)
    assert status["success"] is True, status
    snapshot = tmp_path / "local" / name / _today()
    files = {str(p.relative_to(snapshot)) for p in snapshot.rglob("*") if p.is_file()}
    assert files == {"dumps/notes.db", "dumps/shop.db", "then.txt"}, "without the databases"
    assert (snapshot / "then.txt").read_text() == "notes.db\n", "the second ran after the first"

    ssh_server.sh(f"rm {source}/notes/notes.db {source}/then.txt")
    status = _run_task(ssh_server, tmp_path, task)
    assert status["success"] is False
    assert status["steps"][0]["skip_reason"] == (
        f"before_backup number 1 (sqlite notes.db) on {ssh_server.ip} failed: There is no SQLite "
        f"database at {source}/notes/notes.db, or it is empty")
    assert "then.txt" not in ssh_server.sh(f"ls {source}"), "the rest did not run"


def test_a_look_in_a_source_on_another_machine(ssh_server, tmp_path):
    """#324: over SSH, on a machine without Docker."""
    source = f"/data/it's {tmp_path.name}"
    make = "import sqlite3, sys; sqlite3.connect(sys.argv[1]).execute('CREATE TABLE t (a)')"
    ssh_server.sh(f"""mkdir -p "{source}/shop/global" "{source}/notes" "{source}/shut" &&
        touch "{source}/shop/PG_VERSION" "{source}/shop/global/pg_control" &&
        python3 -c "{make}" "{source}/notes/my notes.db" && chmod 0 "{source}/shut" &&
        printf 'QFI\\373' > "{source}/my vm.qcow2" && truncate -s 3G "{source}/my vm.qcow2" """)
    task = {"name": "x", "dir_source": ssh_server.location(source)}
    result = look(task, ssh_config=ssh_server.ssh_config)
    assert result.error is None and result.in_time and result.docker == "none"
    assert [(one.kind, one.path) for one in result.found] == [
        ("postgres", "shop"), ("sqlite", "notes/my notes.db")]
    assert result.unread == ["shut"]
    assert [(disk.path, disk.size) for disk in result.disks] == [("my vm.qcow2", 3 * 1024 ** 3)]
    left_out = look({**task, "excludes": ["/shop/", "*.db"]}, ssh_config=ssh_server.ssh_config)
    assert left_out.found == []
    gone = look({**task, "dir_source": ssh_server.location("/nope")},
                ssh_config=ssh_server.ssh_config)
    assert "No such file" in gone.error


def test_the_snapshots_on_the_remote_store_after_a_sync(ssh_server, tmp_path):
    """#421: what the sync sent is there, with BusyBox on the other side."""
    name, source = f"look at 'it' {tmp_path.name}", tmp_path / "source"
    odd = ["it's \"q\" $HOME", "new\nline", "-dash", " lead", "a -> b", "é"]
    (source / "sub").mkdir(parents=True)
    for one in odd:
        (source / one).write_text("12345")
    (source / "link").symlink_to("/etc")
    status = _run_task(ssh_server, tmp_path, {"name": name, "dir_source": str(source)})
    assert status["success"], status
    store, config = ssh_server.location("/store"), ssh_server.ssh_config
    assert remote_snapshots.snapshots(store, name, config).names == [_today()]
    entries, total = remote_snapshots.folder(store, name, _today(), "", config)
    assert total == len(odd) + 2
    assert {e.name for e in entries if (e.kind, e.size) == ("file", 5)} == set(odd)
    assert [(e.name, e.target) for e in entries if e.kind == "link"] == [("link", "/etc")]
    ssh_server.sh(f"""cd "/store/{name}/{_today()}" && touch secret && chmod 0 secret &&
        mkdir shut && chmod 0 shut""")
    marked = {e.name for e in remote_snapshots.folder(store, name, _today(), "", config)[0]
              if not e.readable}
    assert marked == {"secret", "shut"}
    for path in ("link", "../..", "none"):
        with pytest.raises(NotInSnapshot):
            remote_snapshots.folder(store, name, _today(), path, config)
    with pytest.raises(PermissionError):
        remote_snapshots.folder(store, name, _today(), "shut", config)
    with pytest.raises(remote_snapshots.CannotLook, match="Permission denied"):
        remote_snapshots.snapshots(f"nobody@{ssh_server.ip}:/store", name, config)
    # And downloading it: each file as it is, and the folder with the tar that is there
    def get(path: str) -> Download:
        return Download(store, name, _today(), path, config)

    for one in (e for e in odd if "\\" not in e):
        with closing(get(one)) as sent:
            assert (sent.kind, b"".join(sent.contents())) == ("file", b"12345"), one
    with closing(get("")) as sent:
        found = {m.path: (m.kind, m.contents and m.contents.read()) for m in sent.members()}
        assert {n for n, what in found.items() if what == ("file", b"12345")} == set(odd)
        assert found["link"][0] == "link" and "secret" not in found
        assert "Permission denied" in dict(sent.not_sent())["secret"]
    for path, wrong in (("link", NotInSnapshot), ("../..", NotInSnapshot),
                        ("secret", PermissionError), ("shut", PermissionError)):
        with pytest.raises(wrong):
            get(path)
    ssh_server.sh(f'cd "/store/{name}/{_today()}" && chmod 700 shut')


def test_a_remote_source_is_backed_up_and_synced_to_the_remote_store(ssh_server, tmp_path):
    name = f"remote-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p {source}/docs && echo first > {source}/docs/a.txt")

    status = _run_task(
        ssh_server,
        tmp_path,
        {
            "name": name,
            "dir_source": ssh_server.location(source),
            # Runs on the source over SSH, before the copy: a dump in the folder backed up
            "before_backup": f"echo dump > {source}/dump.sql",
        },
    )

    assert status["success"] is True, status
    assert _steps(status) == {"backup": True, "retention": True, "sync": True, "space": True}
    assert [s["name"] for s in status["space"]["snapshots"]] == [_today()]
    assert status["space"]["used"] > 0
    # The remote store is counted over SSH, with the tools there (BusyBox on Alpine)
    remote_space = status["space_remote"]
    assert remote_space["errors"] == [], remote_space["errors"]
    assert [s["name"] for s in remote_space["snapshots"]] == [_today()]
    assert remote_space["used"] > 0 and remote_space["full_copies"] > 0
    assert remote_space["store_size"] > remote_space["store_free"] > 0
    snapshot = tmp_path / "local" / name / _today()
    assert (snapshot / "docs" / "a.txt").read_text() == "first\n"
    assert (snapshot / "dump.sql").read_text() == "dump\n"
    remote = _remote_entries(ssh_server, name)
    assert _today() in remote
    assert not [e for e in remote if e.startswith((".in-progress-", ".replaced-"))]
    assert ssh_server.sh(f"cat /store/{name}/{_today()}/docs/a.txt") == "first\n"


def test_a_remote_store_with_a_slow_connection(ssh_server, tmp_path, monkeypatch):
    """Each SSH connection takes more than half a second, in a run that can be stopped, as the
    app's runs can: the look at the store, the sync and the counting there work (#265)."""
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "ssh").write_text(f'#!/bin/sh\nsleep 0.7\nexec {shutil.which("ssh")} "$@"\n')
    (tools / "ssh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    name = f"slow-{tmp_path.name}"
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.txt").write_text("first\n")
    with LogDB(str(tmp_path / "log.db")) as log_db:
        status = _run_task(ssh_server, tmp_path, {"name": name, "dir_source": str(source)},
                           log_db=log_db, stop=StopSignal())
    assert status["success"] is True, status
    assert status["space_remote"]["errors"] == []
    assert [s["name"] for s in status["space_remote"]["snapshots"]] == [_today()]
    assert ssh_server.sh(f"cat /store/{name}/{_today()}/a.txt") == "first\n"


def test_a_store_in_the_source_that_docker_mounts_under_another_path(tmp_path):
    """/srv as /source, with the store in it as /backups; one on a disk of its own, mounted in the
    source too; and one whose place in the source has another folder mounted over it."""
    if shutil.which("docker") is None or subprocess.run(
            ["docker", "info"], capture_output=True).returncode != 0:
        _unavailable("Docker is not running, or not reachable for this user")
    srv, disk = tmp_path / "srv", tmp_path / "disk"
    for folder in (srv / "my backups" / "docs", srv / "disk", srv / "a", disk):
        folder.mkdir(parents=True)
    mounts = [(ROOT / "src", "/app/src"), (srv, "/source"), (srv / "my backups", "/backups"),
              (srv / "my backups" / "docs", "/docs"), (disk, "/source/disk"), (disk, "/disk"),
              (srv / "disk", "/hidden")]
    script = """
from backup_server.locations import own_snapshots, store_excludes
assert store_excludes("/source", ["/backups", "/disk"]) == ["/my backups/", "/disk/"]
assert store_excludes("/source", ["/hidden"]) == []
assert store_excludes("/source/a", ["/backups"]) == []
assert own_snapshots("/docs", "docs", ["/backups"])
assert not own_snapshots("/source", "docs", ["/backups"])
"""
    result = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "-e", "PYTHONPATH=/app/src",
         *(part for here, there in mounts for part in ("-v", f"{here}:{there}:ro")),
         _base_image(), "python3", "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_names_with_quotes_over_ssh(ssh_server, tmp_path):
    """In the task, the source and the store: each goes through a shell on the other machine."""
    odd = f"mark's \"docs\" $HOME {tmp_path.name}"
    quoted = shlex.quote(odd)
    ssh_server.sh(f"mkdir -p /data/{quoted} && echo mine > /data/{quoted}/{quoted}")
    task = {"name": odd, "dir_source": ssh_server.location(f"/data/{odd}")}
    for _ in range(2):
        status = _run_task(ssh_server, tmp_path, task,
                           dir_remote=ssh_server.location(f"/store/{odd}"))
        assert _steps(status) == dict.fromkeys(("backup", "retention", "sync", "space"), True)
    assert ssh_server.sh(f"cat /store/{quoted}/{quoted}/{_today()}/{quoted}") == "mine\n"


def test_a_remote_store_whose_drive_is_not_mounted_gets_no_sync(ssh_server, tmp_path):
    """The store on the other machine is an empty folder, or gone, after it was used."""
    name = f"unmounted-{tmp_path.name}"
    source, store = tmp_path / "source", f"/store/my {name}"
    source.mkdir()
    (source / "a.txt").write_text("a\n")
    task = {"name": name, "dir_source": str(source)}

    with LogDB(":memory:") as log_db:
        def run() -> dict:
            return _run_task(ssh_server, tmp_path, task, log_db=log_db,
                             dir_remote=ssh_server.location(store))

        assert run()["success"] is True
        assert ssh_server.sh(f"ls -A '{store}'").split() == [MARKER, name]

        for leave in (f"mv '{store}' '{store}.away' && mkdir '{store}'", f"rmdir '{store}'"):
            ssh_server.sh(leave)
            status = run()
            assert _steps(status)["backup"] is True and _steps(status)["sync"] is False
            sync = next(s for s in status["steps"] if s["step"] == "sync")
            assert "its drive may not be mounted" in sync["skip_reason"]
            assert ssh_server.sh(f"ls -A '{store}' 2>/dev/null || true") == ""

        ssh_server.sh(f"mv '{store}.away' '{store}'")
        assert run()["success"] is True


def test_the_copy_of_the_settings_goes_to_the_remote_store(ssh_server, tmp_path):
    """Twice, so the one before it is there too, and a machine that is off leaves both."""
    store, data = f"/store/my copies {tmp_path.name}", tmp_path / "data"
    (data / "ssh").mkdir(parents=True)
    shutil.copy(ssh_server.ssh_config, data / "ssh" / "ssh_config")
    config = data / "backup_config.yml"
    config.write_text("tasks:\n  - name: docs\n")
    with LogDB(data / "log.db"):
        pass
    server = settings_copy.Server(config, data / "ssh", data / "log.db")
    backup = {"dir_backup_remote": ssh_server.location(store), "sync_bandwidth_limit": "5M"}
    kept = settings_copy.choose(data, "correct horse battery", "attic")

    assert "its drive may not be mounted" in settings_copy.make(server, backup)
    ssh_server.sh(f"mkdir '{store}' && touch '{store}/{MARKER}'")
    for _ in range(2):
        assert settings_copy.make(server, backup) is None
    off = {"dir_backup_remote": f"{USER}@192.0.2.1:{store}"}
    assert "could not be sent" in settings_copy.make(server, off)
    assert ssh_server.sh(f"ls -A '{store}'").split() == [MARKER, kept.name, kept.previous]

    got = tmp_path / "got.export"
    subprocess.run(["scp", "-q", "-F", str(ssh_server.ssh_config),
                    f"{ssh_server.location(store)}/{kept.name}", str(got)], check=True)
    payload = export_file.unpack(export_file.decrypt(got.read_bytes(), "correct horse battery",
                                                     app_version()))
    assert payload.manifest["tasks"] == ["docs"]

    def tried() -> dict:
        return SettingsTrial(data, ssh_server.location(store), ssh_server.ssh_config).run()

    status = tried()
    assert status["success"] and status["tasks"] == 1, status["message"]
    ssh_server.sh(f"echo damage >> '{store}/{kept.name}'")
    status = tried()
    assert status["faults"] == 1 and "does not open" in status["message"]


def test_a_remote_source_whose_drive_is_not_mounted_makes_no_snapshot(ssh_server, tmp_path):
    """The source on the other machine is an empty folder, after it was backed up."""
    name = f"empty-{tmp_path.name}"
    source = f"/store/my {name}"
    ssh_server.sh(f"mkdir '{source}' && echo a > '{source}/a.txt'")
    task = {"name": name, "dir_source": ssh_server.location(source)}
    snapshot = tmp_path / "local" / name / _today()

    with LogDB(":memory:") as log_db:
        assert _run_task(ssh_server, tmp_path, task, log_db=log_db)["success"] is True

        ssh_server.sh(f"mv '{source}' '{source}.away' && mkdir '{source}'")
        status = _run_task(ssh_server, tmp_path, task, log_db=log_db)
        assert status["success"] is False
        assert "its drive may not be mounted" in status["steps"][0]["skip_reason"]
        assert (snapshot / "a.txt").read_text() == "a\n"
        assert ssh_server.sh(f"cat /store/{name}/{_today()}/a.txt") == "a\n"

        ssh_server.sh(f"rmdir '{source}' && mv '{source}.away' '{source}'")
        assert _run_task(ssh_server, tmp_path, task, log_db=log_db)["success"] is True


def test_the_sync_over_ssh_keeps_to_the_bandwidth_limit(ssh_server, tmp_path):
    """300 kB at 100 KiB per second takes the sync about three seconds."""
    name = f"limited-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p {source} && head -c 300000 /dev/urandom > {source}/photo.raw")

    status = _run_task(
        ssh_server, tmp_path, {"name": name, "dir_source": ssh_server.location(source)},
        bandwidth_limit="100K",
    )

    assert status["success"] is True, status
    sync = next(step for step in status["steps"] if step["step"] == "sync")
    assert sync["dt_end"] - sync["dt_start"] >= 1.5
    assert ssh_server.sh(f"wc -c < /store/{name}/{_today()}/photo.raw").strip() == "300000"


def test_a_second_run_on_a_day_replaces_the_snapshot_on_both_ends(ssh_server, tmp_path):
    name = f"second-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p {source} && echo first > {source}/a.txt && echo same > {source}/b.txt")
    task = {"name": name, "dir_source": ssh_server.location(source)}
    assert _run_task(ssh_server, tmp_path, task)["success"] is True
    inode = f"stat -c %i /store/{name}/{_today()}/b.txt"
    before = ssh_server.sh(inode)
    ssh_server.sh(f"echo second > {source}/a.txt")

    status = _run_task(ssh_server, tmp_path, task)

    assert status["success"] is True, status
    assert (tmp_path / "local" / name / _today() / "a.txt").read_text() == "second\n"
    assert ssh_server.sh(f"cat /store/{name}/{_today()}/a.txt") == "second\n"
    # The unchanged file is a hard link to the version that was there, not a new copy
    assert ssh_server.sh(inode) == before
    remote = _remote_entries(ssh_server, name)
    assert not [e for e in remote if e.startswith((".in-progress-", ".replaced-"))]


def test_a_failing_command_before_the_backup_copies_and_syncs_nothing(ssh_server, tmp_path):
    name = f"failing-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p {source} && echo data > {source}/a.txt")

    status = _run_task(
        ssh_server,
        tmp_path,
        {"name": name, "dir_source": ssh_server.location(source), "before_backup": "exit 3"},
    )

    assert status["success"] is False
    assert _steps(status)["backup"] is False
    assert _steps(status)["space"] is False  # no new snapshot to count
    assert not (tmp_path / "local" / name / _today()).exists()
    assert ssh_server.sh(f"ls -A /store/{name} 2>/dev/null || true") == ""


# --- a restore to a remote source ---------------------------------------------


def _restore(server: SshServer, tmp_path: Path, name: str, source: str, path: str,
             keep: bool) -> dict:
    snapshot = tmp_path / "local" / name / _today()
    return Restore(task=name, snapshot=_today(), path=path, place=snapshot / path,
                   dir_source=server.location(source), keep=keep,
                   ssh_config_file=server.ssh_config).run()


def test_a_file_and_a_folder_are_restored_to_a_remote_source(ssh_server, tmp_path):
    name = f"restore-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p '{source}/my docs' && echo first > '{source}/my docs/a.txt' && "
                  f"chmod 640 '{source}/my docs/a.txt' && echo b > {source}/b.txt")
    assert _run_task(ssh_server, tmp_path, {"name": name,
                                            "dir_source": ssh_server.location(source)})["success"]
    ssh_server.sh(f"echo changed > '{source}/my docs/a.txt' && chmod 600 '{source}/my docs/a.txt'"
                  f" && echo new > '{source}/my docs/new.txt' && rm {source}/b.txt")

    # Replace: the file is back with its rights, a file made since stays
    status = _restore(ssh_server, tmp_path, name, source, "my docs", keep=False)
    assert status["success"], status["message"]
    assert ssh_server.sh(f"cat '{source}/my docs/a.txt'") == "first\n"
    assert ssh_server.sh(f"stat -c %a '{source}/my docs/a.txt'") == "640\n"
    assert ssh_server.sh(f"ls '{source}/my docs'").split() == ["a.txt", "new.txt"]

    # A file that was removed comes back
    assert _restore(ssh_server, tmp_path, name, source, "b.txt", keep=False)["success"]
    assert ssh_server.sh(f"cat {source}/b.txt") == "b\n"

    # Keep: the current folder steps aside, the snapshot's takes its place whole
    status = _restore(ssh_server, tmp_path, name, source, "my docs", keep=True)
    assert status["success"], status["message"]
    aside = status["aside"].rsplit("/", 1)[1]
    assert ssh_server.sh(f"ls '{source}/my docs'").split() == ["a.txt"]
    assert ssh_server.sh(f"ls '{source}/{aside}'").split() == ["a.txt", "new.txt"]


def test_a_file_and_a_folder_go_back_from_the_remote_store(ssh_server, tmp_path):
    """The source and the store on another machine, and nothing left in the local store."""
    name = f"fetch-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p '{source}/my docs' && echo first > '{source}/my docs/a*.txt' && "
                  f"chmod 640 '{source}/my docs/a*.txt' && echo b > {source}/b.txt")
    assert _run_task(ssh_server, tmp_path, {"name": name,
                                            "dir_source": ssh_server.location(source)})["success"]
    shutil.rmtree(tmp_path / "local" / name)

    def restore(path: str, keep: bool = False) -> dict:
        data = tmp_path / "data"
        data.mkdir(exist_ok=True)
        status = RemoteRestore(
            ssh_server.location("/store"), fetch_in(tmp_path / "local", name, data), task=name,
            snapshot=_today(), path=path, dir_source=ssh_server.location(source), keep=keep,
            ssh_config_file=ssh_server.ssh_config).run()
        assert not (tmp_path / "local" / name).exists() and not list(data.iterdir())
        return status

    ssh_server.sh(f"echo changed > '{source}/my docs/a*.txt' && rm {source}/b.txt && "
                  f"echo new > '{source}/my docs/new.txt'")
    status = restore("my docs")
    assert status["success"], status["message"]
    assert ssh_server.sh(f"cat '{source}/my docs/a*.txt'") == "first\n"
    assert ssh_server.sh(f"stat -c %a '{source}/my docs/a*.txt'") == "640\n"
    assert ssh_server.sh(f"ls '{source}/my docs'").split() == ["a*.txt", "new.txt"]
    assert restore("b.txt")["success"]
    assert ssh_server.sh(f"cat {source}/b.txt") == "b\n"

    status = restore("my docs", keep=True)
    assert status["success"], status["message"]
    assert ssh_server.sh(f"ls '{source}/my docs'").split() == ["a*.txt"]
    assert restore("nothing")["message"].startswith("nothing is not in snapshot")


def test_a_few_files_are_tried_from_the_remote_store(ssh_server, tmp_path):
    """After a real sync: all is well, and then one file is damaged and one is gone there."""
    name = f"trial-{tmp_path.name}"
    source = tmp_path / "source"
    (source / "a folder").mkdir(parents=True)
    for n in range(4):
        (source / "a folder" / f"{n} it's.txt").write_text(f"file {n}")
    assert _run_task(ssh_server, tmp_path, {"name": name, "dir_source": str(source)})["success"]

    def tried() -> dict:
        return Trial(name, tmp_path / "local", ssh_server.location("/store"), tmp_path,
                     ssh_server.ssh_config).run()

    status = tried()
    assert status["success"] and status["files"] == 4, status["message"]
    there = f"/store/{name}/{_today()}/a folder"
    ssh_server.sh(f"rm \"{there}/0 it's.txt\"; printf 'FILE 1' > \"{there}/1 it's.txt\"")
    status = tried()
    assert [d["kind"] for d in status["differences"]] == ["missing", "different"]
    assert not list((tmp_path / "local" / name).glob(".in-progress*"))


def test_the_databases_are_tried_from_the_remote_store(ssh_server, tmp_path):
    """After a real backup: the copy that the task makes, and one that was damaged before it."""
    name = f"databases-{tmp_path.name}"
    source = tmp_path / "source"
    source.mkdir()
    for file in ("app.db", "old.sqlite"):
        with closing(sqlite3.connect(source / file, isolation_level=None)) as db:
            db.execute("CREATE TABLE notes (text)")
            db.executemany("INSERT INTO notes VALUES (?)", [("a note",)] * 5000)
    with open(source / "old.sqlite", "r+b") as file:
        file.seek(8192)
        file.write(b"\x55" * 8192)
    task = {"name": name, "dir_source": str(source),
            "before_backup": {"sqlite": {"file": str(source / "app.db")}}}
    assert _run_task(ssh_server, tmp_path, task)["success"]

    status = Trial(name, tmp_path / "local", ssh_server.location("/store"), tmp_path,
                   ssh_server.ssh_config, copies=sqlite_copies(task)).run()
    assert [(one["path"], one["own"], one["state"]) for one in status["databases"]] == [
        ("dumps/app.db", True, "sound"), ("old.sqlite", False, "damaged")], status["message"]
    assert not status["success"] and status["faults"] == 1
    assert not list((tmp_path / "local" / name).glob(".in-progress*"))


@pytest.mark.parametrize("home", ["~/", ""])
def test_folders_in_the_home_folder(ssh_server, tmp_path, home):
    """A source and a store that start with ~, or with nothing, are in the home folder: a dump,
    the backup, the sync, a second sync, the space, a check and a restore all go there."""
    name = f"home-{tmp_path.name}"
    source, store = f"{home}{name} src", f"{home}{name} store"
    ssh_server.sh(f"cd && mkdir '{name} src' && echo first > '{name} src/a.txt'")
    task = {"name": name, "dir_source": ssh_server.location(source)}
    for _ in range(2):
        status = _run_task(ssh_server, tmp_path, task, dir_remote=ssh_server.location(store))
        assert status["success"], status
        assert status["space_remote"]["errors"] == [], status["space_remote"]
    assert ssh_server.sh(f"cat ~/'{name} store/{name}/{_today()}/a.txt'") == "first\n"

    check = Check(task=name, snapshot=_today(), task_dir=tmp_path / "local" / name,
                  against=REMOTE, dir_source=task["dir_source"],
                  dir_remote=ssh_server.location(store),
                  ssh_config_file=ssh_server.ssh_config).run()
    assert check["success"] and check["files"] == 1, check

    ssh_server.sh(f"echo changed > ~/'{name} src/a.txt'")
    status = _restore(ssh_server, tmp_path, name, source, "a.txt", keep=True)
    assert status["success"], status["message"]
    assert ssh_server.sh(f"cat ~/'{name} src/a.txt'") == "first\n"
    assert "~" not in ssh_server.sh("ls -A ~").split()


def test_a_restore_where_the_login_may_not_write_changes_nothing(ssh_server, tmp_path):
    name = f"readonly-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p {source}/docs && echo first > {source}/docs/a.txt")
    assert _run_task(ssh_server, tmp_path, {"name": name,
                                            "dir_source": ssh_server.location(source)})["success"]
    ssh_server.sh(f"echo changed > {source}/docs/a.txt && chmod 555 {source}/docs")
    try:
        status = _restore(ssh_server, tmp_path, name, source, "docs/a.txt", keep=False)
    finally:
        ssh_server.sh(f"chmod 755 {source}/docs")
    assert status["success"] is False
    assert status["message"] == (f"Cannot write to {source}/docs on {ssh_server.ip}: the file "
                                 f"system is read-only, or {USER} may not write there. "
                                 "Nothing was changed.")
    assert ssh_server.sh(f"cat {source}/docs/a.txt") == "changed\n"


# --- checking a snapshot over SSH ---------------------------------------------


def _check(server: SshServer, tmp_path: Path, name: str, source: str, against: str) -> dict:
    return Check(task=name, snapshot=_today(), against=against,
                 task_dir=tmp_path / "local" / name, dir_source=server.location(source),
                 dir_remote=server.location("/store"),
                 ssh_config_file=server.ssh_config).run()


def test_a_snapshot_is_checked_against_the_remote_store_and_a_remote_source(ssh_server,
                                                                          tmp_path):
    name = f"check-{tmp_path.name}"
    source = f"/data/{name}"
    ssh_server.sh(f"mkdir -p {source}/docs && echo first > {source}/docs/a.txt && "
                  f"echo b > {source}/b.txt")
    assert _run_task(ssh_server, tmp_path, {"name": name,
                                            "dir_source": ssh_server.location(source)})["success"]
    assert _check(ssh_server, tmp_path, name, source, REMOTE)["success"]
    assert _check(ssh_server, tmp_path, name, source, SOURCE)["success"]

    # The same size and time, another content: rot on the remote store
    there = f"/store/{name}/{_today()}/docs/a.txt"
    ssh_server.sh(f"touch -r {there} /tmp/{name}.time && echo FIRST > {there} && "
                  f"touch -r /tmp/{name}.time {there}")
    ssh_server.sh(f"echo new > {source}/new.txt")
    status = _check(ssh_server, tmp_path, name, source, REMOTE)
    assert not status["success"] and status["completed"]
    assert status["differences"] == [{"path": "docs/a.txt", "kind": DIFFERENT}]
    status = _check(ssh_server, tmp_path, name, source, SOURCE)
    assert status["success"]
    assert status["differences"] == [{"path": "new.txt", "kind": ADDED}]
