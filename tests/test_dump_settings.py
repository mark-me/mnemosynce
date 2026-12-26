"""Ready-made dump settings: before_backup as a database and its names.

- The settings are checked, in the engine and the config editor.
- The command is the recipe's, with the names quoted, to a temporary name and
  renamed, in the folder of dir_source or where ``to`` says.
- An SQLite file within the source is left out of the backup by itself.
- The command written from the settings is logged; one written by hand is not.
- The config editor shows the command.
- Real runs, without Docker: SQLite with sqlite3 and with Python's sqlite3, and
  a whole backup whose snapshot holds the copy and not the database.
  The other databases are run for real in test_dump_settings_databases.py.
"""

import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest
import yaml

from backup_server.backup_task import BackupTask
from backup_server.config_file import ConfigFile, before_backup_errors
from backup_server.dumps import dump_command, dump_errors, dump_excludes, dump_path

from .test_before_backup import Recorder

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


def _task(settings, dir_source="user@server:/srv/dumps/app/", **extra) -> dict:
    return {"name": "db", "dir_source": dir_source, "before_backup": settings, **extra}


# --- the settings ------------------------------------------------------------


@pytest.mark.parametrize("settings", [
    {"postgres": {"database": "app"}},
    {"postgres": {"database": "app", "user": "me", "container": "app-db", "to": "x.dump"}},
    {"mariadb": {"container": "app-db"}},
    {"mysql": {"database": "app"}},
    {"sqlite": {"file": "/srv/app/app.db"}},
    {"mongodb": {"container": "m"}},
    {"mongodb": {"container": "m", "database": "app", "to": "mongo/"}},
    {"redis": {"container": "r"}},
])
def test_valid_settings(settings):
    assert dump_errors(_task(settings)) == []
    assert before_backup_errors(_task(settings)) == []


@pytest.mark.parametrize("settings, error", [
    ({"oracle": {"database": "x"}}, "must be a command, or one of postgres"),
    ({"postgres": {"database": "a"}, "redis": {"container": "r"}}, "must be a command, or one of"),
    ({}, "must be a command, or one of"),
    ({"postgres": "app"}, "postgres takes settings such as {database: …}"),
    ({"postgres": None}, "postgres needs 'database'"),
    ({"postgres": {"database": "app", "password": "x"}}, "postgres has no setting 'password'"),
    ({"postgres": {"database": "app; rm -rf /"}}, "postgres database must be a name"),
    ({"postgres": {"database": "app", "container": "$(id)"}}, "postgres container must be a name"),
    ({"postgres": {"database": "-app"}}, "postgres database must be a name"),
    ({"mariadb": {}}, "needs 'container' for a database in Docker, or 'database'"),
    ({"mysql": {"container": "c", "database": "d"}}, "not both"),
    ({"sqlite": {"file": "app.db"}}, "sqlite file must be the database file's full path"),
    ({"sqlite": {"file": "/srv/it's.db"}}, "sqlite file must be"),
    ({"redis": {"container": "r", "to": "/abs"}}, "to must be a name or folder within dir_source"),
    ({"redis": {"container": "r", "to": "../up"}}, "to must be a name or folder"),
    ({"redis": {"container": "r", "to": "a/../b"}}, "to must be a name or folder"),
    ({"mongodb": {"database": "app"}}, "mongodb needs 'container'"),
])
def test_invalid_settings(settings, error):
    errors = before_backup_errors(_task(settings))
    assert len(errors) == 1, errors
    assert error in errors[0]
    assert errors[0].startswith("Task 'db': before_backup")


def test_an_sqlite_copy_never_goes_over_the_database():
    errors = dump_errors(_task({"sqlite": {"file": "/srv/app/app.db", "to": "app.db"}},
                               dir_source="/srv/app/"))
    assert errors and "over the database file itself" in errors[0]


def test_the_engine_refuses_wrong_settings(tmp_path):
    config = tmp_path / "config.yml"
    config.write_text(yaml.dump({
        "dir_backup_local": "/l", "dir_backup_remote": "u@h:/r",
        "email_sender": "a@b.c", "email_report": "a@b.c",
        "tasks": [_task({"postgres": {"container": "db"}})],
    }))
    read = ConfigFile(file_config=str(config))
    read.read()
    assert "postgres needs 'database'" in read.refused_tasks["db"][0]


def test_the_timeout_applies_to_settings_too():
    task = _task({"redis": {"container": "r"}}, before_backup_timeout=60)
    assert before_backup_errors(task) == []


# --- the commands ------------------------------------------------------------


@pytest.mark.parametrize("settings, command", [
    ({"postgres": {"container": "app-db", "database": "app"}},
     "docker exec app-db pg_dump -U app -Fc app > /srv/dumps/app/app.dump.tmp "
     "&& mv /srv/dumps/app/app.dump.tmp /srv/dumps/app/app.dump"),
    ({"postgres": {"database": "app", "user": "backup"}},
     "pg_dump -h localhost -U backup -Fc app > /srv/dumps/app/app.dump.tmp "
     "&& mv /srv/dumps/app/app.dump.tmp /srv/dumps/app/app.dump"),
    ({"mariadb": {"container": "app-db"}},
     "docker exec app-db sh -c 'MYSQL_PWD=\"${MARIADB_PASSWORD:-$MYSQL_PASSWORD}\" "
     "mariadb-dump --single-transaction -u\"${MARIADB_USER:-$MYSQL_USER}\" "
     "\"${MARIADB_DATABASE:-$MYSQL_DATABASE}\"' > /srv/dumps/app/app-db.sql.tmp "
     "&& mv /srv/dumps/app/app-db.sql.tmp /srv/dumps/app/app-db.sql"),
    ({"mysql": {"container": "app-db"}},
     "docker exec app-db sh -c 'MYSQL_PWD=\"$MYSQL_PASSWORD\" mysqldump --single-transaction "
     "--no-tablespaces -u\"$MYSQL_USER\" \"$MYSQL_DATABASE\"' > /srv/dumps/app/app-db.sql.tmp "
     "&& mv /srv/dumps/app/app-db.sql.tmp /srv/dumps/app/app-db.sql"),
    ({"mariadb": {"database": "app"}},
     "mariadb-dump -h 127.0.0.1 --single-transaction --no-tablespaces app "
     "> /srv/dumps/app/app.sql.tmp && mv /srv/dumps/app/app.sql.tmp /srv/dumps/app/app.sql"),
    ({"mysql": {"database": "app"}},
     "mysqldump -h 127.0.0.1 --single-transaction --no-tablespaces app "
     "> /srv/dumps/app/app.sql.tmp && mv /srv/dumps/app/app.sql.tmp /srv/dumps/app/app.sql"),
    ({"mongodb": {"container": "app-mongo", "database": "app"}},
     "docker exec app-mongo sh -c 'mongodump --quiet --archive --gzip --db app "
     "--username \"$MONGO_INITDB_ROOT_USERNAME\" --password \"$MONGO_INITDB_ROOT_PASSWORD\" "
     "--authenticationDatabase admin' > /srv/dumps/app/app.archive.gz.tmp "
     "&& mv /srv/dumps/app/app.archive.gz.tmp /srv/dumps/app/app.archive.gz"),
    ({"redis": {"container": "app-redis"}},
     "docker exec app-redis sh -c 'redis-cli --rdb /tmp/dump.rdb > /dev/null "
     "&& cat /tmp/dump.rdb && rm /tmp/dump.rdb' > /srv/dumps/app/dump.rdb.tmp "
     "&& mv /srv/dumps/app/dump.rdb.tmp /srv/dumps/app/dump.rdb"),
])
def test_the_command_is_the_recipes(settings, command):
    assert dump_command(_task(settings)) == command


def test_a_mongodb_dump_of_every_database_is_named_after_the_container():
    command = dump_command(_task({"mongodb": {"container": "app-mongo"}}))
    assert "--db" not in command
    assert command.endswith("/srv/dumps/app/app-mongo.archive.gz")


@pytest.mark.parametrize("dir_source, to, path", [
    ("/srv/dumps", None, "/srv/dumps/app.dump"),
    ("/srv/dumps/", "other.dump", "/srv/dumps/other.dump"),
    ("u@h:/srv/dumps", "pg/", "/srv/dumps/pg/app.dump"),
    ("u@h:/srv/dumps", "pg/app-full.dump", "/srv/dumps/pg/app-full.dump"),
])
def test_where_the_dump_goes(dir_source, to, path):
    names = {"database": "app", **({"to": to} if to else {})}
    task = _task({"postgres": names}, dir_source=dir_source)
    assert dump_path(task) == path
    command = dump_command(task)
    assert command.endswith(f"mv {path}.tmp {path}")
    # A folder of its own is made first
    assert command.startswith("mkdir -p /srv/dumps/pg && ") == ("/pg/" in path)


def test_a_path_with_a_space_is_quoted():
    command = dump_command(_task({"redis": {"container": "r"}}, dir_source="/srv/my dumps/"))
    assert command.endswith("> '/srv/my dumps/dump.rdb.tmp' "
                            "&& mv '/srv/my dumps/dump.rdb.tmp' '/srv/my dumps/dump.rdb'")


@pytest.mark.parametrize("file, dir_source, excludes", [
    ("/srv/app/app.db", "/srv/app/", ["/app.db", "/app.db-wal", "/app.db-shm"]),
    ("/srv/app/data/app.db", "u@h:/srv/app",
     ["/data/app.db", "/data/app.db-wal", "/data/app.db-shm"]),
    ("/srv/other/app.db", "/srv/app", []),
    ("/srv/app2/app.db", "/srv/app", []),
    ("/srv/app/[x].db", "/srv/app", ["/\\[x\\].db", "/\\[x\\].db-wal", "/\\[x\\].db-shm"]),
])
def test_an_sqlite_file_within_the_source_is_left_out(file, dir_source, excludes):
    assert dump_excludes(_task({"sqlite": {"file": file}}, dir_source=dir_source)) == excludes


def test_other_databases_leave_nothing_out():
    assert dump_excludes(_task({"postgres": {"database": "app"}})) == []


# --- in the engine -----------------------------------------------------------


def _backup_task(tmp_path, task, runner=None) -> BackupTask:
    return BackupTask(task=task, dir_local=str(tmp_path / "local"), dir_remote="u@h:/r",
                      work_dir=tmp_path, runner=runner or Recorder(),
                      ssh_config_file=tmp_path / "ssh_config")


def test_the_engine_runs_the_written_command_over_ssh(tmp_path):
    runner = Recorder()
    task = _task({"postgres": {"container": "app-db", "database": "app"}},
                 dir_source="mark@dbhost:/srv/dumps/app/", before_backup_timeout=60)
    _backup_task(tmp_path, task, runner)._backup()
    cmd, kwargs = runner.calls[0]
    assert cmd[-2:] == ["mark@dbhost", dump_command(task)]
    assert kwargs["timeout"] == 60


def test_the_written_command_is_logged(tmp_path, caplog):
    task = _task({"postgres": {"container": "app-db", "database": "app"}})
    with caplog.at_level("INFO"):
        _backup_task(tmp_path, task, Recorder((1, "", "pg_dump: error")))._backup()
    assert dump_command(task) in caplog.text
    log = (tmp_path / "db_before_backup.log").read_text()
    assert f"command: {dump_command(task)}" in log
    assert "pg_dump: error" in log


def test_a_command_written_by_hand_is_still_not_logged(tmp_path, caplog):
    task = {"name": "db", "dir_source": "/x", "before_backup": "PGPASSWORD=hunter2 pg_dump app"}
    with caplog.at_level("INFO"):
        _backup_task(tmp_path, task, Recorder((1, "", "failed")))._backup()
    assert "hunter2" not in caplog.text
    assert "hunter2" not in (tmp_path / "db_before_backup.log").read_text()


def test_the_sqlite_file_joins_the_excludes(tmp_path):
    task = _task({"sqlite": {"file": "/srv/app/app.db"}}, dir_source="/srv/app/",
                 excludes=["tmp", "/app.db"])
    _backup_task(tmp_path, task)
    assert (tmp_path / "excludes.lst").read_text().splitlines() == [
        "tmp", "/app.db", "/app.db-wal", "/app.db-shm"]


# --- the config editor -------------------------------------------------------


def _config(*tasks) -> str:
    return yaml.dump({"dir_backup_local": "/l", "dir_backup_remote": "/r", "email_sender": "a@x",
                      "email_report": "a@x", "tasks": list(tasks)})


def test_the_editor_refuses_wrong_settings(client):
    resp = client.post("/config/", data={"raw_yaml": _config(_task({"postgres": {}}))})
    assert resp.status_code == 422
    assert "postgres needs &#39;database&#39;" in resp.get_data(as_text=True)


def test_the_editor_shows_the_command(client, app):
    task = _task({"postgres": {"container": "app-db", "database": "app"}})
    Path(app.config["CONFIG_PATH"]).write_text(_config(task, {"name": "plain", "dir_source": "/p"}))
    page = client.get("/config/").get_data(as_text=True)
    assert 'id="dump-commands"' in page
    assert "docker exec app-db pg_dump -U app -Fc app &gt; /srv/dumps/app/app.dump.tmp" in page
    assert "plain" not in page.split('id="dump-commands"')[1]


def test_the_editor_shows_no_commands_without_settings(client, app):
    Path(app.config["CONFIG_PATH"]).write_text(_config({"name": "plain", "dir_source": "/p"}))
    assert 'id="dump-commands"' not in client.get("/config/").get_data(as_text=True)


# --- real runs, without Docker -----------------------------------------------


def _database(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("pragma journal_mode=wal")
        db.execute("create table t (v text)")
        db.execute("insert into t values ('kept')")


def _rows(path: Path) -> list:
    with sqlite3.connect(path) as db:
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
        return db.execute("select v from t").fetchall()


def _without_sqlite3(tmp_path: Path) -> str:
    """A PATH with only what the command needs besides sqlite3."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("sh", "mkdir", "mv", "python3"):
        (bin_dir / tool).symlink_to(shutil.which(tool))
    return str(bin_dir)


@pytest.mark.parametrize("tool", ["sqlite3", "python3"])
def test_an_sqlite_copy_is_made(tmp_path, tool):
    if tool == "sqlite3" and shutil.which("sqlite3") is None:
        pytest.skip("sqlite3 is not installed")
    source = tmp_path / "app"
    source.mkdir()
    _database(source / "app.db")
    env = dict(os.environ)
    if tool == "python3":
        env["PATH"] = _without_sqlite3(tmp_path)
    task = _task({"sqlite": {"file": str(source / "app.db")}}, dir_source=f"{source}/")
    subprocess.run(["sh", "-c", dump_command(task)], env=env, check=True)
    assert _rows(source / "dumps" / "app.db") == [("kept",)]
    assert not (source / "dumps" / "app.db.tmp").exists()


@pytest.mark.parametrize("tool", ["sqlite3", "python3"])
@pytest.mark.parametrize("empty_file", [False, True])
def test_a_database_that_is_not_there_fails_the_backup(tmp_path, monkeypatch, tool, empty_file):
    """SQLite would make an empty database, on the machine of the source, and copy that."""
    if tool == "sqlite3" and shutil.which("sqlite3") is None:
        pytest.skip("sqlite3 is not installed")
    if tool == "python3":
        monkeypatch.setenv("PATH", _without_sqlite3(tmp_path))
    source = tmp_path / "the app"
    (source / "dumps").mkdir(parents=True)
    (source / "dumps" / "app.db").write_text("the last good copy")
    file = source / "app.db"
    if empty_file:
        file.touch()
    task = _backup_task(tmp_path, _task({"sqlite": {"file": str(file)}}, dir_source=str(source)),
                        subprocess.run)
    assert task._backup() is False
    assert task._status["steps"][0]["skip_reason"] == (
        "The before_backup command on this machine failed: "
        f"There is no SQLite database at {file}, or it is empty")
    assert file.exists() is empty_file
    assert [p.name for p in (source / "dumps").iterdir()] == ["app.db"]
    assert (source / "dumps" / "app.db").read_text() == "the last good copy"


@needs_rsync
def test_the_snapshot_holds_the_copy_and_not_the_database(tmp_path):
    source = tmp_path / "app"
    source.mkdir()
    _database(source / "app.db")
    (source / "settings.json").write_text("{}")
    name = f"app-{tmp_path.name}"
    env_path = None if shutil.which("sqlite3") else _without_sqlite3(tmp_path)
    # As main does: the task's folder in the local store, where backup.sh reads the excludes
    work_dir = tmp_path / "local" / name
    work_dir.mkdir(parents=True)
    task = BackupTask(
        task={"name": name, "dir_source": f"{source}/",
              "before_backup": {"sqlite": {"file": str(source / "app.db")}}},
        dir_local=str(tmp_path / "local"), dir_remote="u@h:/r", work_dir=work_dir,
    )
    if env_path:
        os.environ["PATH"], old = env_path + os.pathsep + os.environ["PATH"], os.environ["PATH"]
    try:
        assert task._backup() is True
    finally:
        if env_path:
            os.environ["PATH"] = old
    [snapshot] = [d for d in (tmp_path / "local" / name).iterdir() if d.is_dir()]
    assert sorted(p.name for p in snapshot.iterdir()) == ["dumps", "settings.json"]
    assert _rows(snapshot / "dumps" / "app.db") == [("kept",)]
