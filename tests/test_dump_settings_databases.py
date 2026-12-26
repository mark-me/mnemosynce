"""Ready-made dump settings against real databases, as the recipes were tested.

For each database a container from its official image gets a table or key, the
command written from the dump settings makes the dump, and the dump is restored
into a new container, where the data must be back. The commands for a database
on the host run inside the database's container, which then stands for the
host, with the credentials file the recipe names.

They need Docker, and pull the images of PostgreSQL, MariaDB, MySQL, MongoDB
and Redis; without Docker they are skipped, with MNEMOSYNCE_FUNCTIONAL_REQUIRED=1
they fail instead.

    uv run --extra dev pytest -v -m functional tests/test_dump_settings_databases.py
"""

import os
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from backup_server.dumps import dump_command, dump_path

pytestmark = pytest.mark.functional

IMAGES = {
    "postgres": "postgres:17",
    "mariadb": "mariadb:11.8",
    "mysql": "mysql:8.4",
    "mongodb": "mongo:8",
    "redis": "redis:8",
}


@pytest.fixture(scope="module", autouse=True)
def docker():
    if shutil.which("docker") is None or subprocess.run(
        ["docker", "info"], capture_output=True
    ).returncode != 0:
        reason = "Docker is not available"
        if os.environ.get("MNEMOSYNCE_FUNCTIONAL_REQUIRED") == "1":
            pytest.fail(reason)
        pytest.skip(reason)


def _run(*args: str, stdin: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    with open(stdin, "rb") if stdin else open(os.devnull, "rb") as f:
        result = subprocess.run(list(args), stdin=f, capture_output=True)
    if check:
        assert result.returncode == 0, result.stderr.decode(errors="replace")
    return result


def _exec(name: str, script: str, stdin: Path | None = None, check: bool = True) -> str:
    """Run *script* with sh in container *name*, and return its output."""
    return _run("docker", "exec", "-i", name, "sh", "-c", script,
                stdin=stdin, check=check).stdout.decode().strip()


def _wait(ready: Callable[[], bool], what: str, seconds: int = 180) -> None:
    for _ in range(seconds):
        if ready():
            return
        time.sleep(1)
    pytest.fail(f"{what} did not come up within {seconds} s")


@contextmanager
def _container(image: str, *env: str, ready: Callable[[str], bool]) -> Iterator[str]:
    name = f"mnemosynce-dump-{uuid.uuid4().hex[:8]}"
    args = ["docker", "run", "-d", "--rm", "--name", name]
    for item in env:
        args += ["-e", item]
    _run(*args, image)
    try:
        _wait(lambda: ready(name), image)
        yield name
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def _ok(name: str, script: str) -> bool:
    return subprocess.run(["docker", "exec", name, "sh", "-c", script],
                          capture_output=True).returncode == 0


def _dump_here(tmp_path: Path, settings: dict) -> Path:
    """Run the command of *settings* on this machine, for a source in *tmp_path*."""
    task = {"name": "t", "dir_source": f"{tmp_path}/", "before_backup": settings}
    result = subprocess.run(["sh", "-c", dump_command(task)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    dump = Path(dump_path(task))
    assert dump.stat().st_size > 0
    assert not dump.with_name(dump.name + ".tmp").exists()
    return dump


def _dump_in(name: str, settings: dict, folder: str = "/tmp/dumps") -> str:
    """Run the command of *settings* in container *name*, standing for the host."""
    task = {"name": "t", "dir_source": f"user@host:{folder}/", "before_backup": settings}
    _exec(name, f"mkdir -p {folder} && {dump_command(task)}")
    return dump_path(task)


# --- PostgreSQL --------------------------------------------------------------

PG_ENV = ("POSTGRES_USER=app", "POSTGRES_PASSWORD=secret", "POSTGRES_DB=app")
PG_TABLE = "psql -q -U app -d app -c \"create table t (v text); insert into t values ('kept')\""


def _postgres() -> contextmanager:
    # Over TCP only once initdb is done: its temporary server listens on the socket alone
    return _container(IMAGES["postgres"], *PG_ENV,
                      ready=lambda n: _ok(n, "pg_isready -q -h 127.0.0.1 -U app"))


def test_postgres_in_docker(tmp_path):
    with _postgres() as db:
        _exec(db, PG_TABLE)
        dump = _dump_here(tmp_path, {"postgres": {"container": db, "database": "app"}})
    assert dump.name == "app.dump"
    with _postgres() as new:
        _exec(new, "pg_restore -U app -d app --no-owner", stdin=dump)
        assert _exec(new, "psql -tA -U app -d app -c 'select v from t'") == "kept"


def test_postgres_on_the_host(tmp_path):
    with _postgres() as db:
        _exec(db, PG_TABLE)
        _exec(db, "echo 'localhost:5432:*:app:secret' > ~/.pgpass && chmod 600 ~/.pgpass")
        dump = _dump_in(db, {"postgres": {"database": "app"}})
        assert "TABLE DATA public t" in _exec(db, f"pg_restore --list {dump}")


def test_a_failing_dump_keeps_the_last_good_one(tmp_path):
    with _postgres() as db:
        settings = {"postgres": {"container": db, "database": "app"}}
        good = _dump_here(tmp_path, settings).read_bytes()
        task = {"name": "t", "dir_source": f"{tmp_path}/",
                "before_backup": {"postgres": {"container": db, "database": "missing",
                                               "to": "app.dump"}}}
        result = subprocess.run(["sh", "-c", dump_command(task)], capture_output=True)
    assert result.returncode != 0
    assert (tmp_path / "app.dump").read_bytes() == good


# --- MariaDB and MySQL -------------------------------------------------------

MARIADB_ENV = ("MARIADB_USER=app", "MARIADB_PASSWORD=secret", "MARIADB_DATABASE=app",
               "MARIADB_ROOT_PASSWORD=root")
MYSQL_ENV = ("MYSQL_USER=app", "MYSQL_PASSWORD=secret", "MYSQL_DATABASE=app",
             "MYSQL_ROOT_PASSWORD=root")
CLIENT = {"mariadb": "mariadb", "mysql": "mysql"}


def _sql_server(kind: str) -> contextmanager:
    env = MARIADB_ENV if kind == "mariadb" else MYSQL_ENV
    # Over TCP only once set up: the server that sets it up skips networking
    return _container(IMAGES[kind], *env, ready=lambda n: _ok(
        n, f"{CLIENT[kind]} -h 127.0.0.1 -uapp -psecret app -e 'select 1'"))


def _sql(name: str, kind: str, statement: str) -> str:
    return _exec(name, f"{CLIENT[kind]} -h 127.0.0.1 -uapp -psecret -N app -e \"{statement}\"")


@pytest.mark.parametrize("kind", ["mariadb", "mysql"])
def test_mariadb_and_mysql_in_docker(tmp_path, kind):
    prefix = kind.upper()
    with _sql_server(kind) as db:
        _sql(db, kind, "create table t (v text); insert into t values ('kept')")
        dump = _dump_here(tmp_path, {kind: {"container": db}})
    assert dump.name == f"{db}.sql"
    assert dump.read_text().splitlines()[-1].startswith("-- Dump completed")
    with _sql_server(kind) as new:
        _exec(new, f'MYSQL_PWD="${prefix}_PASSWORD" {CLIENT[kind]} -u"${prefix}_USER" '
                   f'"${prefix}_DATABASE"', stdin=dump)
        assert _sql(new, kind, "select v from t") == "kept"


@pytest.mark.parametrize("kind", ["mariadb", "mysql"])
def test_mariadb_and_mysql_on_the_host(kind):
    with _sql_server(kind) as db:
        _sql(db, kind, "create table t (v text); insert into t values ('kept')")
        _exec(db, "printf '[client]\\nuser = app\\npassword = secret\\n' > ~/.my.cnf "
                  "&& chmod 600 ~/.my.cnf")
        dump = _dump_in(db, {kind: {"database": "app"}})
        assert dump.endswith("/app.sql")
        assert _exec(db, f"tail -n 1 {dump}").startswith("-- Dump completed")
        assert "INSERT INTO `t` VALUES" in _exec(db, f"cat {dump}")


def test_mariadb_with_the_names_of_mysql(tmp_path):
    """MariaDB's image takes ``MYSQL_USER`` and the others too, and many use those (#325)."""
    with _container(IMAGES["mariadb"], *MYSQL_ENV, ready=lambda n: _ok(
            n, "mariadb -h 127.0.0.1 -uapp -psecret app -e 'select 1'")) as db:
        _sql(db, "mariadb", "create table t (v text); insert into t values ('kept')")
        dump = _dump_here(tmp_path, {"mariadb": {"container": db}})
    assert "INSERT INTO `t` VALUES" in dump.read_text()


# --- MongoDB -----------------------------------------------------------------

MONGO_ENV = ("MONGO_INITDB_ROOT_USERNAME=root", "MONGO_INITDB_ROOT_PASSWORD=secret")
MONGOSH = "mongosh --quiet -u root -p secret --authenticationDatabase admin"


def _mongo_ready(name: str) -> bool:
    # The entrypoint starts a mongod to make the user, then the real one:
    # both say they wait for connections
    logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
    return (logs.stdout + logs.stderr).count('"Waiting for connections"') >= 2 \
        and _ok(name, f"{MONGOSH} --eval 'db.runCommand({{ping: 1}})'")


def test_mongodb(tmp_path):
    with _container(IMAGES["mongodb"], *MONGO_ENV, ready=_mongo_ready) as db:
        _exec(db, f"{MONGOSH} app --eval \"db.t.insertOne({{v: 'kept'}})\"")
        dump = _dump_here(tmp_path, {"mongodb": {"container": db, "database": "app"}})
    assert dump.name == "app.archive.gz"
    with _container(IMAGES["mongodb"], *MONGO_ENV, ready=_mongo_ready) as new:
        _exec(new, 'mongorestore --quiet --archive --gzip --drop '
                   '--username "$MONGO_INITDB_ROOT_USERNAME" '
                   '--password "$MONGO_INITDB_ROOT_PASSWORD" '
                   '--authenticationDatabase admin', stdin=dump)
        assert _exec(new, f"{MONGOSH} app --eval 'db.t.findOne().v'") == "kept"


# --- Redis -------------------------------------------------------------------


def test_redis(tmp_path):
    with _container(IMAGES["redis"], ready=lambda n: _ok(n, "redis-cli ping")) as db:
        _exec(db, "redis-cli set k kept")
        dump = _dump_here(tmp_path, {"redis": {"container": db}})
    assert dump.name == "dump.rdb"
    name = f"mnemosynce-dump-{uuid.uuid4().hex[:8]}"
    _run("docker", "create", "--name", name, IMAGES["redis"])
    try:
        _run("docker", "cp", str(dump), f"{name}:/data/dump.rdb")
        _run("docker", "start", name)
        _wait(lambda: _ok(name, "redis-cli ping"), "redis")
        assert _exec(name, "redis-cli get k") == "kept"
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
