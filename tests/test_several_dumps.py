"""More than one dump for a task (#322): ``before_backup`` as a list.

Covers what a list is refused for, the order it runs in and where it stops, what the history,
the log and the report say of the one that failed, the time they have together, the files that
stay out, the task form with its blocks, and the file keeping its comments.
"""

import re
import sqlite3
import subprocess
import time

import pytest
import yaml

from backup_server.config_file import before_backup_errors
from tests.test_before_backup import Recorder, _task
from tests.test_dump_settings import needs_rsync
from tests.test_empty_source import Server, _succeeded
from web.messages import stored
from web.task_form import apply, before_blocks, form_values, task_values

SHOP = {"postgres": {"container": "shop-db", "database": "shop", "to": "dumps/"}}
NOTES = {"sqlite": {"file": "/srv/apps/notes/notes.db"}}
SECRET = "PGPASSWORD=hunter2 pg_dump old > /srv/apps/old.sql"


# --- what is refused ----------------------------------------------------------------


def _errors(*before, dir_source="user@server:/srv/apps/"):
    return before_backup_errors(
        {"name": "Apps", "dir_source": dir_source, "before_backup": list(before)})


def test_a_list_of_databases_and_commands_is_valid():
    assert _errors(SHOP, NOTES, SECRET) == _errors(SHOP) == _errors(SECRET) == []


@pytest.mark.parametrize("before, english, dutch", [
    ([], "before_backup is an empty list; leave it out to run nothing.",
     "before_backup is een lege lijst; laat het weg om niets uit te voeren."),
    ([SHOP, ""], "before_backup number 2 must be a command (text), or a database with its "
     "settings.", "before_backup nummer 2 moet een opdracht (tekst) zijn, of een database met de "
     "instellingen ervan."),
    ([[SHOP]], "before_backup number 1 must be a command (text), or a database with its "
     "settings.", "before_backup nummer 1 moet een opdracht (tekst) zijn, of een database met de "
     "instellingen ervan."),
    ([SHOP, {"postgres": {}}], "before_backup number 2: postgres needs 'database'.",
     "before_backup nummer 2: postgres heeft 'database' nodig."),
    ([SHOP, SECRET, SHOP], "before_backup number 3 would write over the dump of number 1, "
     "dumps/shop.dump; set 'to' to another name or folder.",
     "before_backup nummer 3 zou de dump van nummer 1, dumps/shop.dump, overschrijven; geef met "
     "'to' een andere naam of map op."),
    # The name a dump has while it is made
    ([{"postgres": {"database": "a", "to": "x.tmp"}}, {"postgres": {"database": "b", "to": "x"}}],
     "before_backup number 2 would write over the dump of number 1, x.tmp; set 'to' to another "
     "name or folder.", "before_backup nummer 2 zou de dump van nummer 1, x.tmp, overschrijven; "
     "geef met 'to' een andere naam of map op."),
    ([{"postgres": {"database": "a", "to": "notes/notes.db"}}, NOTES],
     "before_backup number 1 would write over the database file of number 2; set 'to' to another "
     "name or folder.", "before_backup nummer 1 zou het databasebestand van nummer 2 "
     "overschrijven; geef met 'to' een andere naam of map op."),
])
def test_a_list_that_is_refused(app, before, english, dutch):
    assert _errors(*before) == [f"Task 'Apps': {english}"]
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        assert stored(f"Task 'Apps': {english}") == f"Taak 'Apps': {dutch}"


def test_two_sqlite_files_of_the_same_name_need_a_folder_each():
    other = {"file": "/srv/apps/recipes/notes.db"}
    assert "number 2 would write over the dump of number 1, dumps/notes.db" in \
        _errors(NOTES, {"sqlite": other})[0]
    assert _errors(NOTES, {"sqlite": {**other, "to": "dumps/recipes/"}}) == []


# --- the engine ---------------------------------------------------------------------


def test_they_run_in_order_over_ssh_and_then_the_backup(tmp_path):
    runner = Recorder()
    _task(tmp_path, "user@server:/srv/apps/", runner, before_backup=[SHOP, SECRET, NOTES])._backup()
    first, second, third, backup = [cmd for cmd, _kwargs in runner.calls]
    assert first[-2] == second[-2] == third[-2] == "user@server"
    assert "pg_dump -U shop" in first[-1] and second[-1] == SECRET and "notes.db" in third[-1]
    assert "backup.sh" in backup[0]
    env = runner.calls[-1][1]["env"]
    assert env["MNEMOSYNCE_DUMP"].splitlines() == ["dumps/shop.dump", "dumps/notes.db"]


def test_every_sqlite_file_is_left_out(tmp_path):
    _task(tmp_path, "/srv/apps/", Recorder(), before_backup=[
        NOTES, SHOP, {"sqlite": {"file": "/srv/apps/a.db"}}])
    assert (tmp_path / "excludes.lst").read_text().splitlines() == [
        "/notes/notes.db", "/notes/notes.db-wal", "/notes/notes.db-shm",
        "/a.db", "/a.db-wal", "/a.db-shm"]


@pytest.mark.parametrize("results, name, dutch", [
    ([(1, "", "no such container")], "number 1 (postgres shop)", "nummer 1 (postgres shop)"),
    ([(0, "", ""), (1, "", "no such container")], "number 2 (a command)",
     "nummer 2 (een opdracht)"),
    ([(0, "", ""), (0, "", ""), (1, "", "no such container")], "number 3 (sqlite notes.db)",
     "nummer 3 (sqlite notes.db)"),
])
def test_the_first_that_fails_stops_the_rest_and_is_named(
        tmp_path, caplog, app, results, name, dutch):
    runner = Recorder(*results)
    task = _task(tmp_path, "user@server:/srv/apps/", runner, before_backup=[SHOP, SECRET, NOTES])
    with caplog.at_level("INFO"):
        assert task._backup() is False
    assert len(runner.calls) == len(results), "the rest and the backup did not run"
    step = task._status["steps"][0]
    said = f"before_backup {name} on server failed: no such container"
    assert step["skip_reason"] == said
    assert f"before_backup {name} on server failed" in caplog.text
    log = (tmp_path / "db_before_backup.log").read_text()
    assert f"before_backup {name} of task 'db' on server: exit code 1" in log
    assert log.count("--- stderr (end) ---") == len(results)
    assert "command: docker exec shop-db" in log.replace("mkdir -p /srv/apps/dumps && ", "")
    assert "hunter2" not in log + caplog.text, "a command of one's own is not logged"
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        assert stored(said) == f"before_backup {dutch} op server is mislukt: no such container"


def test_they_have_the_time_limit_together(tmp_path):
    runner = Recorder()
    slow = lambda cmd, **kwargs: (time.sleep(0.2), runner(cmd, **kwargs))[1]  # noqa: E731
    _task(tmp_path, "/srv", slow, before_backup=["a", "b"], before_backup_timeout=10)._backup()
    first, second = [kwargs["timeout"] for _cmd, kwargs in runner.calls[:2]]
    assert first == 10 and 5 < second <= 9.8


def test_the_time_limit_ends_the_one_that_runs(tmp_path):
    started = time.monotonic()
    task = _task(tmp_path, str(tmp_path), subprocess.run,
                 before_backup=["sleep 0.6", "sleep 20", "touch third"], before_backup_timeout=1)
    assert task._backup() is False
    assert time.monotonic() - started < 10
    assert task._status["steps"][0]["skip_reason"] == (
        "before_backup number 2 (a command) on this machine failed: timed out: all of "
        "before_backup may take 1 s together")


@needs_rsync
def test_a_real_run_on_this_machine(tmp_path, monkeypatch):
    """Two databases: both copies are in the snapshot, and neither counts as a file of the
    source when its drive is gone."""
    for name in ("a", "b"):
        with sqlite3.connect(tmp_path / f"{name}.db") as db:
            db.execute("CREATE TABLE t (a)")
    server = Server(tmp_path, monkeypatch, name="several-dumps", before_backup=[
        {"sqlite": {"file": str(tmp_path / f"{name}.db")}} for name in ("a", "b")])
    assert _succeeded(server.run())
    assert server.files() == ["dumps/a.db", "dumps/b.db", "file.txt"]
    server.empty()
    assert not server.run()["backup"][0]
    assert "file.txt" in server.files()


# --- the task form ------------------------------------------------------------------

TASK = {"name": "Apps", "dir_source": "/srv/apps", "before_backup": [SHOP, SECRET, NOTES],
        "before_backup_timeout": 60}

TEXT = """\
dir_backup_local: /backups
dir_backup_remote: /remote
tasks:
  - name: Apps
    dir_source: /srv/apps
    # Every night
    before_backup:
      # The shop
      - postgres:
          container: shop-db   # in compose
          database: shop
          to: dumps/
      # By hand
      - PGPASSWORD=hunter2 pg_dump old > /srv/apps/old.sql
      # Notes
      - sqlite: {file: /srv/apps/notes/notes.db}   # small
    before_backup_timeout: 60   # a minute
"""


def test_the_form_reads_a_list_and_writes_it_back_the_same():
    values = form_values(TASK)
    assert before_blocks(values) == ["", "_2", "_3"]
    assert values["dump_container"] == "shop-db" and values["before_command_2"] == SECRET
    again = task_values(values, current=TASK)
    assert {key: value for key, value in again.items() if value is not None} == TASK
    assert apply(TEXT, "Apps", again) == TEXT


def test_the_form_writes_a_list_only_for_more_than_one():
    values = form_values(TASK)
    one = {key: value for key, value in values.items() if not key.endswith(("_2", "_3"))}
    assert task_values(one, current=TASK)["before_backup"] == SHOP
    # A number can be missing, after Remove, and the order is that of the numbers
    gone = {f"{key}{end}": value for key, value in form_values({"before_backup": SECRET}).items()
            for end in ("_12", "_2") if key.startswith(("before_kind", "before_command"))}
    gone["before_command_2"] = "first"
    assert task_values(gone)["before_backup"] == ["first", SECRET]
    # "Nothing" is left out
    assert task_values({**values, "before_kind_2": "none"})["before_backup"] == [SHOP, NOTES]
    nothing = {**one, "before_kind": "none"}
    assert task_values(nothing)["before_backup"] is None
    assert task_values(nothing)["before_backup_timeout"] is None


def test_a_list_of_one_in_the_file_stays_one():
    task = {**TASK, "before_backup": [SHOP]}
    assert task_values(form_values(task), current=task)["before_backup"] == [SHOP]


def _written(before) -> str:
    text = apply(TEXT, "Apps", {**TASK, "before_backup": before})
    assert yaml.safe_load(text)["tasks"][0]["before_backup"] == before
    return text


def test_the_file_keeps_its_comments():
    changed = {"postgres": {**SHOP["postgres"], "database": "store"}}
    assert _written([changed, SECRET, NOTES]) == TEXT.replace("database: shop", "database: store")
    redis = {"redis": {"container": "cache"}}
    added = "      - redis:\n          container: cache\n"
    assert _written([SHOP, SECRET, NOTES, redis]) == TEXT.replace(
        "    before_backup_timeout", f"{added}    before_backup_timeout")
    assert _written([SHOP, NOTES]) == TEXT.replace(f"      - {SECRET}\n", "")
    assert _written([SECRET, NOTES]) == TEXT.replace(TEXT[TEXT.index("      - postgres"):
                                                          TEXT.index("      # By hand")], "")
    assert _written([SHOP, redis, NOTES]) == TEXT.replace(f"      - {SECRET}\n", added)
    assert _written([redis, SHOP, SECRET, NOTES]) == TEXT.replace(
        "      - postgres", f"{added}      - postgres")


def test_an_exclude_that_is_added_keeps_the_comments_of_the_others():
    text = 'tasks:\n- name: a\n  excludes:\n  - "*.tmp"   # leftovers\n  - b\n  dir_source: /a\n'
    values = {"name": "a", "dir_source": "/a", "excludes": ["*.tmp", "c", "no"]}
    assert apply(text, "a", values) == text.replace("  - b\n", "  - c\n  - 'no'\n")


@pytest.fixture
def config(app):
    path = app.config["CONFIG_PATH"]
    path.write_text(TEXT.replace("before_backup_timeout", "stale_after_days: 3\n    "
                                 "before_backup_timeout"))
    return path


def test_the_form_shows_each_and_saves_them(client, config):
    page = client.get("/tasks/Apps/edit").get_data(as_text=True)
    form = page.split('id="before-blocks"')[1].split("<template")[0]
    assert form.count("data-before>") == 3
    assert 'value="shop-db"' in form and 'id="before-text-2"' in form
    ids = re.findall(r' id="([^"]+)"', page)
    assert len(ids) == len(set(ids)), "an id twice: a label is of the wrong field"
    before = config.read_text()
    values = form_values(yaml.safe_load(before)["tasks"][0])
    posted = {**values, "old_name": "Apps", "dump_database": "store"}
    assert client.post("/tasks/save", data=posted).status_code == 302
    assert config.read_text() == before.replace("database: shop", "database: store")


def test_a_refused_save_keeps_what_was_typed(client, config):
    values = form_values(TASK)
    resp = client.post("/tasks/save", data={**values, "old_name": "Apps", "dump_file_3": "a.db"})
    assert resp.status_code == 422
    page = resp.get_data(as_text=True)
    assert "before_backup number 3: sqlite file must be" in page
    assert 'value="a.db"' in page and page.split("<template")[0].count("data-before>") == 3


def test_the_editor_shows_the_command_of_each_database(client, config):
    page = client.get("/config/").get_data(as_text=True).split('id="dump-commands"')[1]
    assert "Apps · 1. postgres shop" in page and "Apps · 3. sqlite notes.db" in page
    assert "hunter2" not in page and page.count("<pre") == 2
