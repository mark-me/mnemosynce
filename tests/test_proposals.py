"""What Mnemosynce proposes for a database or an app in a source (#325): the dump or the command
and what to leave out, as the recipes of the guide have them, and how the task form shows it."""

import re
from pathlib import Path

import pytest
import yaml

from backup_server import proposals
from backup_server.config_file import before_backup_errors
from backup_server.dumps import dump_path, each_before, is_dump_settings
from backup_server.look import Look
from backup_server.proposals import COMMANDS, LEAVE_OUT, RECIPES, propose
from backup_server.recognise import KINDS, Container, Found
from web import found_in_source
from web.found_in_source import NAMES, look_in

GUIDE = Path(__file__).parent.parent / "docs-site" / "docs" / "user" / "databases"
SOURCE = "me@server:/srv/apps"


def _container(name, kind, **settings) -> Container:
    return Container(name, KINDS[kind].images[0], settings=settings)


SHOP = Found("postgres", "shop/db", _container("shop-db", "postgres", POSTGRES_USER="shop"))


def _propose(*found, docker="yes", root="/srv/apps", **task):
    return propose(Look(list(found), docker=docker, root=root),
                   {"name": "Apps", "dir_source": SOURCE, **task})


def _one(found, **more):
    [proposal] = _propose(found, **more)
    return proposal


# --- the recipes ------------------------------------------------------------------


def _recipe(kind) -> dict:
    text = (GUIDE / f"{RECIPES[kind]}.md").read_text(encoding="utf-8")
    return yaml.safe_load(re.search(r"```yaml\n(.*?)```", text, re.DOTALL)[1])[0]


def test_every_kind_has_a_recipe_and_a_name():
    assert RECIPES.keys() == NAMES.keys() == {*KINDS, "sqlite"}
    assert all((GUIDE / f"{page}.md").is_file() for page in RECIPES.values())


@pytest.mark.parametrize("kind", COMMANDS)
def test_the_commands_are_those_of_the_guide(kind):
    name, command = COMMANDS[kind]
    assert command.format(name) == _recipe(kind)["before_backup"]


@pytest.mark.parametrize("kind, folder", [
    ("home-assistant", ""), ("vaultwarden", ""), ("immich", ""), ("nextcloud", "html/")])
def test_what_is_left_out_is_that_of_the_guide(kind, folder):
    assert [f"/{folder}{name}" for name in LEAVE_OUT[kind]] == _recipe(kind)["excludes"]


# --- the databases ----------------------------------------------------------------


@pytest.mark.parametrize("found, before", [
    (SHOP, {"container": "shop-db", "database": "shop", "to": "dumps/"}),
    (Found("postgres", "db", _container("a", "postgres")),
     {"container": "a", "database": "postgres", "to": "dumps/"}),
    (Found("postgres", "db", _container("a", "postgres", POSTGRES_USER="me", POSTGRES_DB="b")),
     {"container": "a", "database": "b", "user": "me", "to": "dumps/"}),
    (Found("mysql", "db", _container("a", "mysql", MYSQL_USER="u", MYSQL_DATABASE="d")),
     {"container": "a", "to": "dumps/"}),
    (Found("mariadb", "db", _container("a", "mariadb", MYSQL_USER="u", MARIADB_DATABASE="d")),
     {"container": "a", "to": "dumps/"}),
    (Found("mongodb", "db", _container("a", "mongodb", MONGO_INITDB_ROOT_USERNAME="u")),
     {"container": "a", "to": "dumps/"}),
    (Found("redis", "db", _container("a", "redis")), {"container": "a", "to": "dumps/"}),
])
def test_a_dump_of_a_database(found, before):
    one = _one(found)
    assert one.before == {found.kind: before} and one.missing == ()
    assert one.excludes == (f"/{found.path}/",)
    task = {"name": "x", "dir_source": SOURCE, "before_backup": one.before}
    assert before_backup_errors(task) == []


@pytest.mark.parametrize("found, more, note", [
    (Found("mariadb", "db", _container("a", "mariadb")), {}, proposals.NO_USER),
    (Found("mysql", "db", _container("a", "mysql", MYSQL_USER="u")), {}, proposals.NO_USER),
    (Found("mongodb", "db", _container("a", "mongodb")), {}, proposals.NO_USER),
    (Found("postgres", ""), {}, proposals.DATA_FOLDER),
    (SHOP, {"dir_source": "/srv/apps", "docker": "none"}, proposals.THIS_SERVER),
    (Found("postgres", "db", _container("a", "postgres", POSTGRES_DB="my app")), {},
     proposals.NO_NAME),
    (Found("sqlite", "it's.db"), {}, proposals.NO_NAME),
    (Found("paperless-ngx", ""), {}, proposals.EXPORT),
    (Found("forgejo", "git"), {}, proposals.EXPORT),
    (Found("vaultwarden", "v", parts=("v/db.sqlite3",)),
     {"dir_source": "/srv/apps", "docker": "none"}, proposals.THIS_SERVER),
])
def test_where_there_is_nothing_to_fill_in(found, more, note):
    one = _one(found, **more)
    assert not one.usable and one.note == note


def test_what_it_could_not_find_out_is_a_field_to_fill_in():
    one = _one(Found("postgres", "shop/db"), docker="refused")
    assert one.before == {"postgres": {"to": "dumps/"}}
    assert one.missing == ("container", "database")


def test_an_sqlite_file():
    one = _one(Found("sqlite", "notes/notes.db"))
    assert one.before == {"sqlite": {"file": "/srv/apps/notes/notes.db"}}
    assert one.excludes == (), "the dump settings leave it out by themselves"
    here = _one(Found("sqlite", "a.db"), dir_source="/srv/apps/", docker="none")
    assert here.before == {"sqlite": {"file": "/srv/apps/a.db"}}
    home = _one(Found("sqlite", "a.db"), dir_source="me@server:~/apps", root="/home/me/apps")
    assert home.before == {"sqlite": {"file": "/home/me/apps/a.db"}}
    assert home.excludes == ("/a.db", "/a.db-wal", "/a.db-shm")


def test_each_dump_gets_a_name_of_its_own():
    found = [Found("sqlite", "a/app.db"), Found("sqlite", "b/app.db"), SHOP,
             Found("postgres", "old/db", _container("old", "postgres", POSTGRES_DB="shop"))]
    there = {"redis": {"container": "x", "to": "dumps/app.db"}}
    befores = [one.before for one in _propose(*found, before_backup=there)]
    task = {"name": "x", "dir_source": SOURCE, "before_backup": [there, *befores]}
    assert before_backup_errors(task) == []
    assert [dump_path(one) for one in each_before(task)] == [
        f"/srv/apps/dumps/{name}" for name in (
            "app.db", "a/app.db", "b/app.db", "shop.dump", "old/db/shop.dump")]


def test_a_folder_with_a_wildcard_in_its_name():
    assert _one(Found("redis", "a[1]*", _container("r", "redis"))).excludes == (r"/a\[1\]\*/",)


# --- the apps ---------------------------------------------------------------------


def test_the_command_of_an_app():
    one = _one(Found("vaultwarden", "vault", _container("my-vault", "vaultwarden"),
                     ("vault/db.sqlite3",)))
    assert one.before.startswith("docker exec my-vault sh -c '/vaultwarden backup")
    assert one.excludes[0] == "/vault/db.sqlite3" and one.note is None
    ha = Found("home-assistant", "", parts=("home-assistant_v2.db",))
    unknown = _one(ha, excludes=["/home-assistant.log*"])
    assert unknown.before == COMMANDS["home-assistant"][1].format("homeassistant")
    assert unknown.note == proposals.CHECK_CONTAINER
    assert "/home-assistant.log*" not in unknown.excludes, "a line that is there already"
    assert _propose(Found("home-assistant", "")) == [], "with its data in another database"


def test_immich_makes_its_own_dumps():
    found = Found("immich", "library", parts=("postgres",))
    one = _one(found)
    assert one.before is None and one.note == proposals.OWN_DUMPS
    assert one.excludes == ("/library/thumbs/", "/library/encoded-video/", "/postgres/")
    assert _propose(found, excludes=["thumbs", "/library/encoded-video/", "/postgres"]) == []


def test_nextcloud_takes_a_script():
    found = Found("nextcloud", "html")
    assert _one(found).note == proposals.SCRIPT and _one(found).usable
    left = list(_one(found).excludes)
    assert not _one(found, excludes=left).usable, "the database is still to do"
    assert _propose(found, excludes=left, before_backup="/srv/dump.sh") == []


# --- the page ---------------------------------------------------------------------


def _found_there(monkeypatch, *found, **more):
    seen = {}

    def look(task, stores, ssh_config):
        seen.update(task=task, stores=stores)
        return Look(list(found), **{"docker": "yes", "root": "/srv/apps", **more})
    monkeypatch.setattr(found_in_source, "look", look)
    return seen


FORM = {"name": "Apps", "source_kind": "remote", "source_login": "me@server",
        "source_path": "/srv/apps", "excludes": "tmp\n", "before_kind": "command",
        "before_command": "echo hi"}


@pytest.fixture
def config(app):
    path = app.config["CONFIG_PATH"]
    path.write_text("dir_backup_local: /l\ndir_backup_remote: a@b:/r\n"
                    "tasks:\n  - name: Apps\n    dir_source: /srv\n")
    return path


def test_what_the_form_gets(client, config, monkeypatch):
    seen = _found_there(monkeypatch, SHOP)
    result = client.post("/tasks/look", data=FORM).json
    assert seen["task"]["dir_source"] == SOURCE and seen["task"]["excludes"] == ["tmp"]
    assert seen["task"]["before_backup"] == "echo hi" and seen["stores"] == ["/l", "a@b:/r"]
    [one] = result["found"]
    assert one["title"] == "PostgreSQL in shop/db"
    assert {"label": "Container", "value": "shop-db"} in one["details"]
    assert one["link"].endswith("user/databases/postgresql/")
    [use] = one["actions"]
    assert use["excludes"] == ["/shop/db/"] and use["missing"] == ""
    assert use["before"]["before_kind"] == "dump" and use["before"]["dump_database"] == "shop"
    assert (result["says"], result["more"], result["unseen"]) == ("", "", [])


def test_what_it_says_when_there_is_less(client, config, monkeypatch):
    _found_there(monkeypatch)
    result = client.post("/tasks/look", data=FORM).json
    assert result["found"] == []
    assert "No database, app or large changing file found" in result["says"]
    _found_there(monkeypatch, in_time=False, unread=["a", "b", "c", "d"])
    assert client.post("/tasks/look", data=FORM).json["unseen"] == [
        "It did not look everywhere: the time was up.",
        "It did not look everywhere: it may not read a, b, c, …."]
    _found_there(monkeypatch, error="no answer within 7 seconds")
    assert "no answer within 7 seconds" in client.post("/tasks/look", data=FORM).json["says"]
    _found_there(monkeypatch, *(Found("sqlite", f"{n}.db") for n in range(12)))
    result = client.post("/tasks/look", data=FORM).json
    assert len(result["found"]) == 10 and result["more"] == "And 2 more."
    _found_there(monkeypatch, Found("postgres", "db"), docker="refused")
    [one] = client.post("/tasks/look", data=FORM).json["found"]
    assert "may not use Docker" in one["text"] and one["actions"][0]["missing"] == "dump_container"


@pytest.mark.parametrize("form", [
    {}, {"source_path": "relative"}, {"source_kind": "remote", "source_login": "server",
                                      "source_path": "/srv"}])
def test_without_a_source_it_does_not_look(client, config, monkeypatch, form):
    monkeypatch.setattr(found_in_source, "look", None)
    assert client.post("/tasks/look", data=form).json is None


def test_every_note_has_its_text(app):
    notes = [value for name, value in vars(proposals).items()
             if name.isupper() and isinstance(value, str)]
    assert len(notes) == 9
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        for note in notes:
            one = proposals.Proposal(SHOP, "postgresql", note=note)
            assert len(found_in_source._texts(one, Look([]))) == 2 or \
                note == proposals.CHECK_CONTAINER


def test_look_in_takes_a_task_of_the_file(app, config):
    """A real look, in a folder without anything."""
    config.parent.joinpath("empty").mkdir()
    with app.test_request_context():
        result = look_in({"name": "x", "dir_source": str(config.parent / "empty")})
    assert result["found"] == [] and "No database" in result["says"]


def test_the_settings_and_the_recipes_agree_on_what_a_dump_is():
    for kind in ("postgres", "mariadb", "mongodb", "redis", "sqlite"):
        assert is_dump_settings(_recipe(kind)["before_backup"])
