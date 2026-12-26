"""What each page does with a configuration that is missing, empty or cannot be used (#286).

Every page reads ``backup_config.yml``. A mistake in it must not take the web UI down, as that is
where it is told and put right, and no save may write over a file that could not be read.
"""

import os
from pathlib import Path

import pytest
import yaml

from web import config_file, config_history, scheduler
from web.routes import ssh_keys
from web.setup_state import connection_targets, get_setup_status, mark_setup_complete

GOOD = yaml.dump({
    "dir_backup_local": "/srv/backups", "dir_backup_remote": "user@host:/remote",
    "schedule": {"cron": "0 3 * * *", "enabled": True},
    "tasks": [{"name": "docs", "dir_source": "/data"}]}).encode()

# No settings in it yet
NOTHING = {"missing": None, "empty": b"", "a comment": b"# nothing yet\n"}
# Text, but no settings
NO_SETTINGS = {"not yaml": b"tasks: [unclosed\nx: y: z\n", "a list": b"- a\n- b\n",
               "a text": b"just text\n"}
# YAML that is right, with a value that is not
WRONG_VALUE = {"a date that does not exist": GOOD + b"since: 2027-13-45\n"}
# No text to show
NO_TEXT = {"not utf-8": b"# caf\xe9\n" + GOOD, "not readable": GOOD, "a folder": None}

# Where a page goes instead while the configuration cannot be used; None for a page that shows
PAGES = {
    "/": "/setup/", "/dashboard/": "/setup/", "/dashboard/history": "/setup/",
    "/progress/": "/setup/", "/schedule/": "/setup/", "/snapshots/": "/setup/",
    "/snapshots/docs/": "/setup/", "/tasks/": "/setup/", "/tasks/new": "/setup/",
    "/tasks/docs/edit": "/setup/", "/tasks/docs/delete": "/setup/",
    "/setup/": "/setup/stores", "/setup/tasks": "/setup/stores",
    "/setup/tasks/new": "/setup/stores", "/setup/ssh-keys": "/setup/schedule",
    "/setup/connections": "/setup/schedule",
    "/setup/config": None, "/config/": None, "/config/history/": None, "/general/": None,
    "/connections/": None, "/ssh-keys/": None, "/transfer/": None,
}
SAVES = [
    ("/schedule/save", {"cron": "0 5 * * *", "enabled": "on"}),
    ("/schedule/save", {"cron": "0 5 * * *", "enabled": "on", "task_name": "docs"}),
    ("/schedule/remove", {}),
    ("/schedule/email", {"email_when": "weekly", "email_summary_day": "monday",
                         "email_summary_time": "08:00"}),
    ("/tasks/save", {"name": "new", "source_kind": "local", "source_path": "/data"}),
    ("/tasks/docs/delete", {}),
    ("/general/save", {"local_path": "/a", "remote_kind": "local", "remote_path": "/b"}),
    ("/setup/stores", {"local_path": "/a", "remote_kind": "local", "remote_path": "/b"}),
    ("/setup/tasks/save", {"name": "new", "source_kind": "local", "source_path": "/data"}),
]


def kinds(*groups):
    return pytest.mark.parametrize(
        "content", [pytest.param((name, content), id=name)
                    for group in groups for name, content in group.items()])


@pytest.fixture
def config(app, content):
    """The configuration as *content* has it, after a setup that was finished."""
    with app.app_context():
        mark_setup_complete()
    path = Path(app.config["CONFIG_PATH"])
    path.unlink()
    name, data = content
    if name == "a folder":
        path.mkdir()
    elif data is not None:
        path.write_bytes(data)
    if name == "not readable":
        if os.geteuid() == 0:
            pytest.skip("root reads every file")
        path.chmod(0)
    yield path
    if path.is_file():
        path.chmod(0o600)


@pytest.fixture
def web(app):
    """A client for which setup is as it is, unlike ``client``."""
    return app.test_client()


# ---------------------------------------------------------------------------
# Every page, as it was before the file was read in one place
# ---------------------------------------------------------------------------

def _pages_answer(web):
    for page, elsewhere in PAGES.items():
        response = web.get(page)
        assert (response.status_code, response.headers.get("Location")) == \
            ((302, elsewhere) if elsewhere else (200, None)), page


@kinds(NOTHING, NO_SETTINGS)
def test_every_page_answers(web, config):
    _pages_answer(web)


@kinds(NOTHING)
def test_without_settings_setup_starts_with_the_stores(web, config):
    assert web.get("/setup/stores").status_code == 200
    assert web.get("/setup/schedule").status_code == 200


@kinds(NOTHING, NO_SETTINGS)
def test_nothing_is_known_without_settings(app, config):
    with app.test_request_context():
        status = get_setup_status(app)
        assert not any(status[key] for key in ("config", "stores", "tasks", "schedule",
                                               "complete", "has_remote_sources"))
        assert connection_targets(app) == [] == ssh_keys._config_hosts()
        assert ssh_keys.remote_store()["kind"] == "none"
        assert scheduler.load_schedule(app) is None
        assert scheduler.load_task_schedule(app, "docs") is None
        assert scheduler.load_email_settings(app) == \
            {"when": "every_run", "day": "monday", "time": "08:00"}


@kinds(NOTHING)
def test_without_settings_there_are_no_tasks(app, config):
    assert scheduler.load_task_names(app) == []


@kinds(NO_SETTINGS)
def test_a_mistake_is_not_the_same_as_no_tasks(app, config):
    with app.test_request_context(), pytest.raises(scheduler.TaskConfigError):
        scheduler.load_task_names(app)


@pytest.mark.parametrize("content, line, said", [
    (("not yaml", NO_SETTINGS["not yaml"]), 2, "YAML syntax error on line 2, column 2"),
    (("a list", NO_SETTINGS["a list"]), None, "must be made of settings"),
    (("a text", NO_SETTINGS["a text"]), None, "must be made of settings"),
])
def test_the_pages_say_what_is_wrong(web, config, line, said):
    to_line = f"?line={line}" if line else ""
    general = web.get("/general/").get_data(as_text=True)
    assert said in general and f'href="/config/{to_line}"' in general
    assert web.get("/setup/stores").headers["Location"] == f"/setup/config{to_line}"
    assert said in web.get("/setup/config").get_data(as_text=True)


@kinds(NO_SETTINGS)
def test_no_form_writes_over_a_mistake(web, config, content):
    for url, form in SAVES:
        assert web.post(url, data=form).status_code in (302, 422), url
        assert config.read_bytes() == content[1], url


@kinds(NOTHING, NO_SETTINGS)
def test_the_editor_puts_it_right(web, config):
    assert web.post("/config/", data={"raw_yaml": GOOD.decode()}).status_code == 302
    assert config.read_bytes() == GOOD


# ---------------------------------------------------------------------------
# A file that took nearly every page down before: a value or a text that cannot be read
# ---------------------------------------------------------------------------

@kinds(WRONG_VALUE, NO_TEXT)
def test_no_page_fails_on_a_file_that_cannot_be_read(web, config):
    _pages_answer(web)


@pytest.mark.parametrize("content, said, dutch", [
    (("a date", WRONG_VALUE["a date that does not exist"]),
     "a value that cannot be read, such as a date", "een waarde die niet te lezen is"),
    (("not utf-8", NO_TEXT["not utf-8"]), "is not text in UTF-8", "is geen tekst in UTF-8"),
    (("a folder", None), "The configuration file cannot be read",
     "Het configuratiebestand is niet te lezen"),
])
def test_the_pages_say_why_it_cannot_be_read(web, config, said, dutch):
    assert web.get("/setup/stores").headers["Location"] == "/setup/config"
    for page in ("/general/", "/setup/config"):
        assert said in web.get(page).get_data(as_text=True)
        assert dutch in web.get(page, headers={"Accept-Language": "nl"}).get_data(as_text=True)


@kinds(WRONG_VALUE, NO_SETTINGS, NO_TEXT)
def test_jobs_go_on_without_settings(app, config):
    with app.test_request_context():
        scheduler.refresh_jobs(app)
        assert scheduler._load_task_schedules(app) == {}
        with pytest.raises(scheduler.TaskConfigError):
            scheduler.load_task_names(app)


@kinds(NO_TEXT)
def test_nothing_is_written_over_a_file_that_cannot_be_read(web, app, config, content):
    with app.app_context():
        version = write_version(config)
    puts_back = (f"/config/history/{version}/restore", {})
    for url, form in [*SAVES, ("/config/", {"raw_yaml": GOOD.decode()}), puts_back]:
        assert web.post(url, data=form).status_code in (302, 422), url
        if content[1] is None:
            assert config.is_dir()
        else:
            mode = config.stat().st_mode
            config.chmod(0o600)
            assert config.read_bytes() == content[1], url
            config.chmod(mode)
    page = web.post("/config/", data={"raw_yaml": GOOD.decode()}).get_data(as_text=True)
    assert "The configuration file" in page and "0 3 * * *" in page  # what was typed is kept


def write_version(config: Path) -> str:
    """An earlier version in the history, as a save kept it."""
    folder = config_history.history_dir(config)
    folder.mkdir()
    (folder / "20270101-000000-000000-editor.yml").write_bytes(GOOD)
    return "20270101-000000-000000-editor"


def test_the_editor_refuses_a_value_that_cannot_be_read(client, app):
    before = Path(app.config["CONFIG_PATH"]).read_bytes()
    response = client.post("/config/", data={
        "raw_yaml": WRONG_VALUE["a date that does not exist"].decode()})
    assert response.status_code == 422
    assert "a value that cannot be read" in response.get_data(as_text=True)
    assert Path(app.config["CONFIG_PATH"]).read_bytes() == before


def test_the_file_is_read_in_one_place():
    """The other modules get the settings from ``web.config_file``."""
    root = Path(config_file.__file__).parent
    texts = {path.relative_to(root).as_posix(): path.read_text() for path in root.rglob("*.py")}
    reads = [name for name, text in texts.items()
             if "yaml.safe_load(" in text and "read_text(" in text]
    assert reads == ["config_file.py"]


def test_a_password_in_the_file_is_not_shown(app):
    settings, error = config_file.parse("password: hunter2: x\n")
    with app.test_request_context():
        assert settings == {} and "hunter2" not in config_file.problem_text(error)
