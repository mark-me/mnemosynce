"""Every way to save the configuration: what is in the file afterwards, the version in the history,
what the page says and where it goes (#287).

The setup is as it is on a server, so nothing is told that it is finished: these tests know no
function of the pages or of what is behind them.
"""

import ast
from pathlib import Path

import pytest

from web import config_history as history
from web import routes, scheduler
from web.setup_state import mark_setup_complete

CONFIG = """\
# My backups
dir_backup_local: {here}/local   # the big disk
dir_backup_remote: backup@nas:/volume1
email_sender: me@example.com
email_report: me@example.com

schedule: {{cron: "0 4 * * *", enabled: true}}

tasks:
  # The photos come first
  - name: photos
    dir_source: {here}/photos   # on the big disk
  - name: laptop
    dir_source: me@laptop:/home/me
"""
GENERAL = {"local_path": "{here}/local", "remote_kind": "remote", "remote_login": "backup@nas",
           "remote_path": "/volume1", "email": "on", "email_sender": "me@example.com",
           "email_report": "me@example.com", "monthly_check": "on"}
PHOTOS = {"old_name": "photos", "name": "photos", "source_kind": "local",
          "source_path": "{here}/photos", "before_kind": "none", "schedule_kind": "global"}
TEST_AGAIN = ("warning", "Configuration saved. It names other machines than before: test the "
                         "connections below again.")

# What is sent, what changes in the text, the source of the version, where it goes, what it says
SAVES = {
    "the editor": (
        "/config/", {"raw_yaml": CONFIG.replace("# My", "# Our")}, ("# My", "# Our"),
        "editor", "/config/", [("success", "Configuration saved successfully.")]),
    "the editor, back to a page": (
        "/config/?next=setup.step_config", {"raw_yaml": CONFIG.replace("# My", "# Our")},
        ("# My", "# Our"), "setup", "/setup/config",
        [("success", "Configuration saved successfully.")]),
    "the editor, with another machine": (
        "/config/", {"raw_yaml": CONFIG.replace("@laptop", "@pc")}, ("@laptop", "@pc"),
        "editor", "/connections/", [TEST_AGAIN]),
    "the editor, with a folder that is not there": (
        "/config/", {"raw_yaml": CONFIG.replace("/photos", "/<gone>")}, ("/photos", "/<gone>"),
        "editor", "/config/",
        [("warning", "Folder not found: &#34;{here}/&lt;gone&gt;&#34; (task &#34;photos&#34;). "
                     "Check the path, and in Docker that the folder is mounted in the container."),
         ("success", "Configuration saved successfully.")]),
    "the General page": (
        "/general/save", {**GENERAL, "store_warning_days": "30"},
        ("report: me@example.com\n", "report: me@example.com\nstore_warning_days: 30\n"),
        "settings_form", "/general/", [("success", "General settings saved.")]),
    "the task form": (
        "/tasks/save", {**PHOTOS, "excludes": "*.tmp"},
        ("on the big disk\n", "on the big disk\n    excludes:\n      - '*.tmp'\n"),
        "task_form", "/tasks/", [("success", "Task 'photos' saved.")]),
    "the task form, with another machine": (
        "/tasks/save", {**PHOTOS, "source_kind": "remote", "source_login": "me@pc",
                        "source_path": "/photos"},
        ("{here}/photos ", "me@pc:/photos "), "task_form", "/connections/", [TEST_AGAIN]),
    "deleting a task": (
        "/tasks/photos/delete", {},
        ("  - name: photos\n    dir_source: {here}/photos   # on the big disk\n", ""),
        "task_form", "/tasks/", [("success", "Task 'photos' deleted; its snapshots are kept.")]),
    "the first step of the wizard": (
        "/setup/stores", {**GENERAL, "email_report": "you@example.com"},
        ("email_report: me@", "email_report: you@"), "setup", "/setup/",
        [("success", "The stores and the email addresses are saved.")]),
    "the wizard's task": (
        "/setup/tasks/save", {**PHOTOS, "source_path": "{here}/other"},
        ("{here}/photos ", "{here}/other "), "setup", "/setup/tasks",
        [("success", "Task 'photos' saved.")]),
    "the wizard's task, on another machine": (
        "/setup/tasks/save", {**PHOTOS, "name": "photos", "source_kind": "remote",
                              "source_login": "me@pc", "source_path": "/photos"},
        ("{here}/photos ", "me@pc:/photos "), "setup", "/connections/", [TEST_AGAIN]),
    "the Schedule page": (
        "/schedule/save", {"cron": "0 5 * * *", "enabled": "on"}, ('"0 4 * * *"', "0 5 * * *"),
        "schedule", "/schedule/",
        [("success", "Global schedule saved and active: 0 5 * * *")]),
}
every_save = pytest.mark.parametrize("url, form, change, source, goes_to, says", SAVES.values(),
                                     ids=SAVES.keys())


@pytest.fixture
def config(app, tmp_path) -> Path:
    for folder in ("local", "photos", "other"):
        (tmp_path / folder).mkdir()
    path = Path(app.config["CONFIG_PATH"])
    path.write_text(CONFIG.format(here=tmp_path))
    with app.app_context():
        mark_setup_complete()
    return path


@pytest.fixture
def web(app, config):
    return app.test_client()


def _here(form: dict, tmp_path) -> dict:
    return {key: value.format(here=tmp_path) for key, value in form.items()}


def _said(web) -> list[tuple[str, str]]:
    with web.session_transaction() as session:
        return [(kind, str(text)) for kind, text in session.pop("_flashes", [])]


@every_save
def test_a_save(web, config, tmp_path, url, form, change, source, goes_to, says):
    before = config.read_text()
    response = web.post(url, data=_here(form, tmp_path))
    assert (response.status_code, response.headers.get("Location")) == (302, goes_to)
    old, new = (part.format(here=tmp_path) for part in change)
    assert before.count(old) >= 1
    assert config.read_text() == before.replace(old, new)
    assert [v["source"] for v in history.versions(config)] == [source, "found"]
    newest = history.versions(config)[0]["id"]
    assert history.read_version(config, newest) == config.read_text()
    assert _said(web) == [(kind, text.format(here=tmp_path)) for kind, text in says]


@every_save
def test_the_backups_run_by_what_is_saved(web, app, config, tmp_path, url, form, change, source,
                                          goes_to, says):
    web.post(url, data=_here(form, tmp_path))
    jobs = {job.id for job in scheduler.get_scheduler().get_jobs()
            if job.id.startswith("backup_task_")}
    assert jobs == {f"backup_task_{name}" for name in scheduler.load_task_names(app)}
    assert ("backup_task_photos" in jobs) == (url != "/tasks/photos/delete")


@pytest.mark.parametrize("url, form, said", [
    ("/config/", {"raw_yaml": "tasks: [<b>"}, "YAML syntax error on line 1"),
    ("/config/", {"raw_yaml": CONFIG.replace("name: laptop", "name: photos")},
     "used more than once"),
    ("/general/save", {**GENERAL, "store_warning_days": "soon"}, "store_warning_days"),
    ("/tasks/save", {**PHOTOS, "name": "laptop"}, "used more than once"),
    ("/setup/tasks/save", {**PHOTOS, "name": "laptop"}, "used more than once"),
])
def test_what_is_refused_leaves_the_file(web, config, tmp_path, url, form, said):
    before = config.read_text()
    response = web.post(url, data=_here(form, tmp_path) if "tasks: [" not in str(form) else form)
    assert response.status_code == 422 and said in response.get_data(as_text=True)
    assert config.read_text() == before and history.versions(config) == []


def test_what_is_refused_is_not_put_in_the_cookie(web, config):
    web.post("/config/", data={"raw_yaml": "password: hunter2: x"})
    with web.session_transaction() as session:
        assert "hunter2" not in str(dict(session))


def test_another_store_is_confirmed_first(web, config, tmp_path):
    form = {**_here(GENERAL, tmp_path), "local_path": str(tmp_path / "other")}
    before = config.read_text()
    for url in ("/general/save", "/setup/stores"):
        page = web.post(url, data=form)
        assert page.status_code == 422 and "they are not moved" in page.get_data(as_text=True)
        assert config.read_text() == before
    form["confirmed"] = f"{tmp_path}/other | backup@nas:/volume1"
    assert web.post("/general/save", data=form).status_code == 302
    assert config.read_text() == before.replace(f"{tmp_path}/local", f"{tmp_path}/other")


def test_an_earlier_version_is_put_back(web, config):
    before = config.read_text()
    web.post("/config/", data={"raw_yaml": before.replace("# My", "# Our")})
    _said(web)
    found = history.versions(config)[-1]["id"]
    response = web.post(f"/config/history/{found}/restore")
    assert response.headers["Location"] == "/config/history/"
    assert _said(web) == [("success", "The earlier version is put back.")]
    assert config.read_text() == before
    assert [v["source"] for v in history.versions(config)] == ["restore", "editor", "found"]


@pytest.mark.parametrize("url, form", [
    ("/general/check", GENERAL), ("/setup/stores/check", GENERAL),
    ("/tasks/check", PHOTOS), ("/setup/tasks/check", PHOTOS)])
def test_a_check_says_what_a_save_would_and_writes_nothing(web, config, tmp_path, url, form):
    before = config.read_text()
    form = _here(form, tmp_path)
    assert web.post(url, data=form).get_json()["errors"] == []
    folder = "local_path" if "local_path" in form else "source_path"
    notes = web.post(url, data={**form, folder: "/not/there"}).get_json()["notes"]
    assert any("Folder not found" in note["text"] and "/not/there" in note["text"]
               for note in notes)
    assert config.read_text() == before and history.versions(config) == []


def test_the_first_configuration(web, app, config, tmp_path):
    """The wizard, before there is a file: the stores, then a task, then the machines."""
    config.unlink()
    (tmp_path / "setup_state.json").unlink()
    assert web.post("/setup/stores", data=_here(GENERAL, tmp_path)).headers["Location"] == "/setup/"
    assert "tasks: []" in config.read_text()
    form = {**_here(PHOTOS, tmp_path), "old_name": ""}
    assert web.post("/setup/tasks/save", data=form).headers["Location"] == "/setup/tasks"
    assert "- name: photos" in config.read_text()
    assert [v["source"] for v in history.versions(config)] == ["setup", "setup"]
    raw = config.read_text().replace("backup@nas", "backup@other")
    response = web.post("/config/?next=setup.step_config", data={"raw_yaml": raw})
    assert response.headers["Location"] == "/setup/connections"


def test_no_page_uses_the_inner_functions_of_another():
    """A name that starts with an underscore is of its own page; what pages share is beside them."""
    found = []
    for path in Path(routes.__path__[0]).glob("*.py"):
        tree = ast.parse(path.read_text())
        pages = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("web.routes"):
                pages |= {name.asname or name.name for name in node.names}
                found += [f"{path.name}: {name.name}" for name in node.names
                          if name.name.startswith("_")]
        found += [f"{path.name}: {node.value.id}.{node.attr}" for node in ast.walk(tree)
                  if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                  and node.value.id in pages and node.attr.startswith("_")]
    assert found == []
