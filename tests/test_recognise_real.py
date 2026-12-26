"""Looking in the folders of real databases and apps (#324), each in a container of its image.

They need Docker, and are skipped or fail without it as ``test_functional.py`` does. The larger
apps are not here, as their images take gigabytes: Home Assistant, Immich, Nextcloud and
Paperless-ngx were looked at by hand, and ``test_recognise.py`` has the files they wrote.

    uv run --extra dev pytest -v -m functional tests/test_recognise_real.py
"""

import sqlite3
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from backup_server.backup_task import BackupTask
from backup_server.config_file import before_backup_errors
from backup_server.proposals import propose
from backup_server.recognise import look
from tests.test_dump_settings_databases import IMAGES, docker  # noqa: F401 (fixture)

pytestmark = pytest.mark.functional

# The folder of each in the source, its folder in the container, and its settings
REAL = {
    "postgres": ("shop/db", IMAGES["postgres"], "/var/lib/postgresql/data",
                 ["POSTGRES_PASSWORD=hunter2", "POSTGRES_USER=me", "POSTGRES_DB=shop"]),
    "mariadb": ("maria", IMAGES["mariadb"], "/var/lib/mysql", ["MARIADB_ROOT_PASSWORD=hunter2"]),
    "mysql": ("a/b/c/mysql", IMAGES["mysql"], "/var/lib/mysql", ["MYSQL_ROOT_PASSWORD=hunter2"]),
    "mongodb": ("mongo", IMAGES["mongodb"], "/data/db", []),
    "redis": ("cache", IMAGES["redis"], "/data", []),
    "vaultwarden": ("vault", "vaultwarden/server:1.37.5", "/data", []),
    "forgejo": ("git", "codeberg.org/forgejo/forgejo:15", "/data",
                ["FORGEJO__security__INSTALL_LOCK=true"]),
}


def _docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True)


def test_each_is_recognised_with_its_container(tmp_path):
    source = tmp_path / "source"
    run = f"mnemosynce-recognise-{uuid.uuid4().hex[:8]}"

    def start(kind):
        folder, image, inside, settings = REAL[kind]
        (source / folder).mkdir(parents=True)
        started = _docker("run", "-d", "--name", f"{run}-{kind}", "-v",
                          f"{source / folder}:{inside}", *(f"-e{one}" for one in settings), image)
        assert started.returncode == 0, started.stderr

    def seen():
        result = look({"name": "x", "dir_source": str(source)})
        return result, {one.kind: (one.path, one.container and one.container.name)
                        for one in result.found}

    expected = {kind: (REAL[kind][0], f"{run}-{kind}") for kind in REAL}
    try:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(start, REAL))
        # As this user, who may not read most of them, and then with every folder open
        for command in ("true", "chmod -R a+rX /source"):
            ends = time.monotonic() + 90
            while True:
                _docker("exec", f"{run}-redis", "redis-cli", "save")
                _docker("run", "--rm", "-v", f"{source}:/source", IMAGES["redis"], "sh", "-c",
                        command)
                result, found = seen()
                if found == expected or time.monotonic() > ends:
                    break
                time.sleep(2)
            assert found == expected, result
            assert result.in_time and result.docker == "yes"
            assert "hunter2" not in repr(result)
        postgres = next(one for one in result.found if one.kind == "postgres")
        assert postgres.container.settings == {"POSTGRES_USER": "me", "POSTGRES_DB": "shop"}
    finally:
        _docker("rm", "-fv", *(f"{run}-{kind}" for kind in REAL))
        # They belong to the users of the containers
        _docker("run", "--rm", "-v", f"{source}:/source", IMAGES["redis"], "sh", "-c",
                "rm -rf /source/*")


def test_a_task_made_with_the_proposals(tmp_path):
    """From the look to a restore (#325): a real PostgreSQL and a real Vaultwarden, the task that
    their proposals make, its backup, and the dumps put back."""
    source = tmp_path / "source"
    run = f"mnemosynce-propose-{uuid.uuid4().hex[:8]}"
    db, vault = f"{run}-db", f"{run}-vault"
    task = {"name": run, "dir_source": str(source)}

    def wait(ready):
        ends = time.monotonic() + 90
        while not ready():
            assert time.monotonic() < ends
            time.sleep(1)

    try:
        for name, kind in ((db, "postgres"), (vault, "vaultwarden")):
            folder, image, inside, settings = REAL[kind]
            (source / folder).mkdir(parents=True)
            started = _docker("run", "-d", "--name", name, "-v", f"{source / folder}:{inside}",
                              *(f"-e{one}" for one in settings), image)
            assert started.returncode == 0, started.stderr
        sql = ["exec", db, "psql", "-h", "127.0.0.1", "-U", "me", "-d", "shop", "-tAc"]
        wait(lambda: _docker(*sql, "SELECT 1").returncode == 0)
        _docker(*sql, "CREATE TABLE t (v text); INSERT INTO t VALUES ('kept')")
        wait(lambda: len(look(task).found) == 2)

        found = propose(look(task), task)
        task |= {"before_backup": [one.before for one in found],
                 "excludes": [line for one in found for line in one.excludes]}
        assert before_backup_errors(task) == []
        # The keys of Vaultwarden are for its own user alone
        _docker("run", "--rm", "-v", f"{source}:/source", IMAGES["redis"], "sh", "-c",
                "chmod -R a+rX /source/vault")
        work = tmp_path / "local" / run
        work.mkdir(parents=True)
        status = BackupTask(task=task, dir_local=str(tmp_path / "local"), dir_remote="",
                            work_dir=work)
        assert status._backup(), status._status
        [snapshot] = [path for path in work.iterdir() if path.is_dir()]
        files = {str(path.relative_to(snapshot)) for path in snapshot.rglob("*")}
        assert {"dumps/shop.dump", "vault/backup.sqlite3", "vault/rsa_key.pem"} <= files
        assert not {"vault/db.sqlite3", "shop/db"} & files
        assert look(task).found == [] or propose(look(task), task) == []

        with sqlite3.connect(snapshot / "vault/backup.sqlite3") as copy:
            assert copy.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert copy.execute("SELECT count(*) FROM users").fetchone() == (0,)
        _docker("exec", db, "createdb", "-U", "me", "again")
        with open(snapshot / "dumps/shop.dump", "rb") as dump:
            subprocess.run(["docker", "exec", "-i", db, "pg_restore", "-U", "me", "-d", "again"],
                           stdin=dump, check=True)
        assert _docker("exec", db, "psql", "-U", "me", "-d", "again", "-tAc",
                       "SELECT v FROM t").stdout.strip() == "kept"
    finally:
        _docker("rm", "-fv", db, vault)
        _docker("run", "--rm", "-v", f"{source}:/source", IMAGES["redis"], "sh", "-c",
                "rm -rf /source/*")
