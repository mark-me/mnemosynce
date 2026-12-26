"""Looking in a source for databases and apps (#324): what says that one is there, what a task
leaves out or makes a dump of already, the time limit, and what is asked of Docker.

These lay out the files that each one writes, and have a ``docker`` of their own.
``test_recognise_real.py`` has the real databases and apps, and ``test_functional.py`` SSH.
"""

import json
import os
import sqlite3
import stat
import time

import pytest

from backup_server import recognise
from backup_server.recognise import SCRIPT, look
from backup_server.stop import Stopped, StopSignal
from tests.test_dump_settings import needs_rsync

pytestmark = needs_rsync

# What each writes, as seen in the folders of the real ones; a slash is a folder
LAYOUTS = {
    "postgres": ["PG_VERSION", "global/pg_control", "base/5/PG_VERSION"],
    "mariadb": ["ibdata1", "mysql/", "aria_log_control"],
    "mysql": ["ibdata1", "mysql/", "mysql.ibd"],
    "mongodb": ["WiredTiger", "storage.bson", "journal/"],
    "redis": ["dump.rdb"],
    "home-assistant": [".HA_VERSION", ".storage/", "home-assistant_v2.db"],
    "vaultwarden": ["rsa_key.pem", "db.sqlite3", "db_20261226_170000.sqlite3"],
    "immich": ["upload/.immich", "backups/.immich", "library/.immich"],
    "nextcloud": ["occ", "config/config.php"],
    "paperless-ngx": ["media/documents/originals/", "data/db.sqlite3"],
    "forgejo": ["gitea/conf/app.ini", "gitea/gitea.db"],
}


def _lay_out(folder, files):
    for name in files:
        path = folder / name
        if name.endswith("/"):
            path.mkdir(parents=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if ".db" in name or ".sqlite" in name:
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE t (a)")
        else:
            path.write_text("x")


@pytest.fixture
def source(tmp_path):
    (tmp_path / "source").mkdir()
    return tmp_path / "source"


@pytest.fixture(autouse=True)
def docker(tmp_path, monkeypatch):
    """A ``docker`` that says what the test gives it, before the real one, if any. It is without
    containers at first, and keeps how it was called."""
    folder = tmp_path / "bin"
    folder.mkdir()
    program = folder / "docker"

    def say(output="", error="", code=0):
        (folder / "output").write_text(output)
        (folder / "error").write_text(error)
        program.write_text(f"""#!/bin/sh
printf '%s\\n' "$*" >> {folder}/calls
cat {folder}/error >&2
[ {code} = 0 ] || exit {code}
[ "$1" = ps ] && {{ [ -s {folder}/output ] && echo 1234; exit 0; }}
cat {folder}/output
""")
        program.chmod(0o755)

    say()
    say.calls = lambda: (folder / "calls").read_text()
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    return say


def _container(name, image, *mounts, **settings) -> str:
    return "\n".join([f"container {json.dumps('/' + name)}", f"image {json.dumps(image)}",
                      *(f"mount {json.dumps(str(a))} {json.dumps(b)}" for a, b in mounts),
                      *(f"setting {json.dumps(f'{k}={v}')}" for k, v in settings.items())]) + "\n"


def _found(source, **task) -> list[tuple[str, str]]:
    result = look({"name": "x", "dir_source": str(source), **task})
    assert result.error is None and result.in_time
    return [(one.kind, one.path) for one in result.found]


# --- what is there --------------------------------------------------------------


@pytest.mark.parametrize("kind", LAYOUTS)
@pytest.mark.parametrize("folder", ["", "a/b/c/d"])
def test_each_is_recognised_by_its_files(source, kind, folder):
    _lay_out(source / folder, LAYOUTS[kind])
    assert _found(source) == [(kind, folder)], "once, without its parts"


def test_every_kind_has_a_test():
    assert LAYOUTS.keys() == recognise.KINDS.keys()


def test_a_part_of_the_files_is_not_enough(source):
    for number, files in enumerate(LAYOUTS.values()):
        if len(files) > 1 and "db.sqlite3" not in files:
            _lay_out(source / str(number), files[1:2])
    assert {kind for kind, _path in _found(source)} <= {"sqlite"}


def test_an_sqlite_file_is_known_by_its_first_bytes(source):
    _lay_out(source, ["notes.db", "it's a [name].sqlite", "deep/a/b/c/d.db", "deep/a/b/c/d/e.db"])
    (source / "text.db").write_text("SQLite is not in here")
    (source / "empty.db").touch()
    (source / "link.db").symlink_to(source / "notes.db")
    assert _found(source) == [("sqlite", "it's a [name].sqlite"), ("sqlite", "notes.db"),
                              ("sqlite", "deep/a/b/c/d.db")], "four folders deep, and no links"


def test_an_app_has_its_databases(source):
    _lay_out(source / "vault", LAYOUTS["vaultwarden"])
    _lay_out(source / "vault", ["other.db"])
    app, other = look({"name": "x", "dir_source": str(source)}).found
    assert app.parts == ("vault/db.sqlite3", "vault/db_20261226_170000.sqlite3")
    assert (other.kind, other.path) == ("sqlite", "vault/other.db"), "not one of Vaultwarden's"


# --- what the task leaves out, and does already -----------------------------------


def test_what_the_task_leaves_out_is_not_looked_at(source):
    _lay_out(source / "shop/db", LAYOUTS["postgres"])
    _lay_out(source / "notes", ["a.db"])
    _lay_out(source / "store", ["b.db"])
    all_of_it = [("sqlite", "notes/a.db"), ("postgres", "shop/db"), ("sqlite", "store/b.db")]
    assert _found(source) == all_of_it
    assert _found(source, excludes=["/shop/db/"]) == [all_of_it[0], all_of_it[2]]
    assert _found(source, excludes=["*.db"]) == [all_of_it[1]]
    assert _found(source, excludes=["notes", "db/"]) == [("sqlite", "store/b.db")]
    result = look({"name": "x", "dir_source": str(source)}, stores=[str(source / "store"), "a@b:/"])
    assert [one.path for one in result.found] == ["notes/a.db", "shop/db"]


def test_a_dump_that_is_made_already_is_not_named(source, docker):
    _lay_out(source / "shop", LAYOUTS["postgres"])
    _lay_out(source / "shop2", LAYOUTS["postgres"])
    _lay_out(source, ["notes.db", "dumps/notes.db", "dumps/dump.rdb"])
    docker(_container("shop-db", "postgres:17", (source / "shop", "/var/lib/postgresql/data"))
           + _container("two", "postgres:17", (source / "shop2", "/var/lib/postgresql/data")))
    dumps = [{"postgres": {"container": "shop-db", "database": "shop"}},
             {"sqlite": {"file": str(source / "notes.db")}},
             {"redis": {"container": "cache", "to": "dumps/"}}]
    assert _found(source, before_backup=dumps) == [("postgres", "shop2")]
    # A command of one's own, that names the container or the file
    assert _found(source, before_backup=[
        "docker exec shop-db pg_dump app > x", "sqlite3 notes.db '.backup dumps/notes.db'",
        dumps[2]]) == [("postgres", "shop2")]


def test_a_task_that_is_half_filled_in(source):
    _lay_out(source, ["a.db"])
    for before in ("", {"postgres": {}}, {"sqlite": None}, [], [None, {"x": 1}], None):
        assert _found(source, before_backup=before) == [("sqlite", "a.db")]


# --- the container ----------------------------------------------------------------


def test_the_container_that_uses_the_folder(source, docker):
    _lay_out(source / "shop/db", LAYOUTS["postgres"])
    docker(_container("copy", "backup-tool", (source / "shop/db", "/in"))
           + _container("proxy", "nginx", (source, "/srv"))
           + _container("shop-db", "registry:5000/postgres:17@sha256:ab",
                        (source / "shop/db", "/var/lib/postgresql/data"),
                        POSTGRES_USER="me", POSTGRES_DB="shop"))
    result = look({"name": "x", "dir_source": str(source)})
    assert result.docker == "yes"
    container = result.found[0].container
    assert container.name == "shop-db"
    assert container.settings == {"POSTGRES_USER": "me", "POSTGRES_DB": "shop"}


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read every folder")
def test_a_folder_it_may_not_read_is_known_by_its_container(source, docker):
    for name in ("db", "other", "third"):
        _lay_out(source / name, LAYOUTS["postgres"])
        (source / name).chmod(0)
    docker(_container("shop-db", "postgres:17", (source / "db", "/var/lib/postgresql/data"))
           + _container("web", "postgres-exporter", (source / "other", "/config")))
    try:
        result = look({"name": "x", "dir_source": str(source)})
        left_out = look({"name": "x", "dir_source": str(source), "excludes": ["/db/"]})
    finally:
        for name in ("db", "other", "third"):
            (source / name).chmod(stat.S_IRWXU)
    assert [(one.kind, one.path) for one in result.found] == [("postgres", "db")]
    assert result.unread == ["other", "third"]
    assert left_out.found == []


@pytest.mark.parametrize("error, code, says", [
    ("permission denied while trying to connect to the docker API", 1, "refused"),
    ("Cannot connect to the Docker daemon. Is it running?", 1, "off"),
])
def test_without_the_use_of_docker(source, docker, error, code, says):
    _lay_out(source, LAYOUTS["postgres"])
    docker(error=error, code=code)
    result = look({"name": "x", "dir_source": str(source)})
    assert result.docker == says and result.found[0].container is None


def test_no_password_is_asked_for_or_kept(source, docker):
    _lay_out(source, LAYOUTS["postgres"])
    docker(_container("db", "postgres", (source, "/var/lib/postgresql/data"),
                      POSTGRES_PASSWORD="hunter2", POSTGRES_USER="me"))
    assert "hunter2" not in repr(look({"name": "x", "dir_source": str(source)}))
    asked = docker.calls().split("--format")[1]
    assert "POSTGRES_USER" in asked
    for word in ("PASS", "SECRET", "TOKEN", "KEY", "{{json .Config.Env}}", "{{json .}} "):
        assert word not in asked and word not in "".join(recognise._SETTINGS)
    assert asked.count("{{json .}}") == 1, "only a setting that has one of the names"


# --- the time, and what cannot be read ----------------------------------------------


def _slow(tmp_path, name, script):
    program = tmp_path / "bin" / name
    program.write_text(f"#!/bin/sh\n{script}\n")
    program.chmod(0o755)


def test_a_source_that_takes_too_long(source, tmp_path):
    """What was seen by then counts, and it ends in time."""
    line = "-rw-r--r-- 1 2026/12/26 17:00:00"
    _lay_out(source, ["a.db"])
    _slow(tmp_path, "rsync", f"echo 'drwxr-xr-x 1 2026/12/26 17:00:00 .'; echo '{line} a.db'\n"
                             f"printf '{line} b.d'; sleep 30")
    started = time.monotonic()
    result = look({"name": "x", "dir_source": str(source)}, time_limit=2)
    assert time.monotonic() - started < 4
    assert not result.in_time and result.error is None
    assert [one.path for one in result.found] == ["a.db"]


def test_docker_that_does_not_answer(source, tmp_path):
    _lay_out(source, ["a.db"])
    _slow(tmp_path, "docker", "sleep 30")
    started = time.monotonic()
    result = look({"name": "x", "dir_source": str(source)}, time_limit=2)
    assert time.monotonic() - started < 5
    assert not result.in_time and [one.path for one in result.found] == ["a.db"]


def test_a_large_source_ends_in_time(source):
    for folder in range(200):
        (source / f"{folder}/deep/er").mkdir(parents=True)
        for number in range(50):
            (source / f"{folder}/deep/er/{number}.jpg").touch()
    _lay_out(source / "199/deep", ["a.db"])
    assert _found(source) == [("sqlite", "199/deep/a.db")]


@pytest.mark.parametrize("where, says", [
    ("/not-there", "No such file or directory"), ("-x", "starts with a dash"),
])
def test_a_source_that_is_not_there(where, says):
    result = look({"name": "x", "dir_source": where})
    assert says in result.error and result.found == []


def test_it_ends_when_it_is_asked_to(source):
    stop = StopSignal()
    stop.stop()
    with pytest.raises(Stopped):
        look({"name": "x", "dir_source": str(source)}, stop=stop)


def test_it_writes_nothing():
    """The script only reads: no redirection to a file, and only these programs."""
    assert not [part for part in SCRIPT.replace("2>&1", "").replace("2>/dev/null", "")
                .replace(">/dev/null", "").split("{{")[0].split() if part.startswith(">")]
    assert "docker inspect" in SCRIPT and "docker ps" in SCRIPT and "docker exec" not in SCRIPT
