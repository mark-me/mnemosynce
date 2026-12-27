"""The task form (#108)."""

import html
import re

import pytest
import yaml

from web import config_history as history
from web import scheduler
from web.config_text import TaskNotFound
from web.task_form import apply, delete, form_values, task_values

CONFIG = """\
# My backups
dir_backup_local: /backups   # the big disk
dir_backup_remote: "backup@nas:/volume1/backups"
email_sender: me@example.com
email_report: me@example.com
schedule:
  cron: 0 4 * * *
  enabled: true
tasks:
  # photos first
  - name: photos
    dir_source: /data/photos
    excludes:
      - "*.tmp"   # editors' leftovers
    custom_field: keep me
  - name: docs
    dir_source: jan@pc:/home/jan/docs   # the laptop
"""


def _form(**fields) -> dict:
    form = {"old_name": "", "name": "music", "source_kind": "local", "source_login": "",
            "source_path": "/data/music", "excludes": "", "before_kind": "none",
            "before_command": "", "dump_kind": "postgres", "before_timeout": "",
            "schedule_kind": "global", "cron": "0 3 * * *", "sync_bandwidth_limit": "",
            "stale_after_days": ""}
    form.update(fields)
    return form


# --- writing a task into the file ---------------------------------------------------


def test_a_changed_task_leaves_the_rest_of_the_file_as_it_was():
    values = task_values(_form(old_name="photos", name="photos", source_path="/data/photos",
                               excludes="*.tmp", stale_after_days="3"),
                         current={"name": "photos"})
    text = apply(CONFIG, "photos", values)
    assert text == CONFIG.replace("    custom_field: keep me\n",
                                  "    stale_after_days: 3\n    custom_field: keep me\n")


def test_a_field_that_changes_is_written_again():
    values = task_values(_form(name="photos", source_path="/data/pictures", excludes="*.tmp"))
    text = apply(CONFIG, "photos", values)
    assert "    dir_source: /data/pictures\n" in text
    assert '      - "*.tmp"   # editors\' leftovers\n' in text   # unchanged, comment and all
    assert "    custom_field: keep me\n" in text                  # unknown to the form


def test_a_new_task_goes_at_the_end_in_the_style_of_the_file():
    values = task_values(_form(excludes="cache/\n\n*.part\n", schedule_kind="own",
                               cron="0 22 * * *"))
    text = apply(CONFIG, None, values)
    assert text.startswith(CONFIG)
    assert text[len(CONFIG):] == (
        "  - name: music\n"
        "    dir_source: /data/music\n"
        "    excludes:\n"
        "      - cache/\n"
        "      - '*.part'\n"
        "    schedule:\n"
        "      cron: 0 22 * * *\n"
        "      enabled: true\n")


def test_a_file_with_its_dashes_at_the_margin_keeps_them():
    text = "tasks:\n- name: a\n  dir_source: /a\n"
    assert apply(text, None, task_values(_form(name="b", source_path="/b"))) == \
        text + "- name: b\n  dir_source: /b\n"


def test_a_task_is_deleted_and_the_others_stay():
    text = delete(CONFIG, "docs")
    assert "name: docs" not in text and "# photos first" in text
    assert yaml.safe_load(text)["tasks"][0]["custom_field"] == "keep me"


NOTES = """\
tasks:
  # photos first
  - name: photos
    dir_source: /data/photos
    stale_after_days: 3   # emptied in the form

  # the laptop, when it is on
  - name: docs
    dir_source: /docs
    # at night
    before_backup:
      postgres:
        container: db   # the old one
        database: app
        user: me

# the end
email_admin: a@b
"""


def test_the_comment_above_the_next_task_stays():
    """#262"""
    photos = {"name": "photos", "dir_source": "/data/photos"}
    assert apply(NOTES, "photos", photos) == NOTES.replace(
        "    stale_after_days: 3   # emptied in the form\n", "")
    assert delete(NOTES, "photos") == NOTES.replace("""\
  - name: photos
    dir_source: /data/photos
    stale_after_days: 3   # emptied in the form
""", "")
    assert delete(NOTES, "docs") == NOTES[:NOTES.index("  - name: docs")] \
        + NOTES[NOTES.index("\n# the end"):]


def test_deleting_the_only_task_keeps_the_comments_around_it():
    text = "tasks:   # mine\n  # first\n  - name: a\n    dir_source: /a\n    # b\n\n# end\nx: 1\n"
    assert delete(text, "a") == "tasks: []   # mine\n  # first\n    # b\n\n# end\nx: 1\n"


def test_a_dump_that_changes_keeps_only_what_the_form_gives():
    docs = {"name": "docs", "dir_source": "/docs"}
    changed = {**docs, "before_backup": {"postgres": {"container": "db", "database": "new"}}}
    assert apply(NOTES, "docs", changed) == NOTES.replace("database: app", "database: new") \
        .replace("        user: me\n", "")
    other = {**docs, "before_backup": {"sqlite": {"file": "/a.db"}}}
    text = apply(NOTES, "docs", other)
    assert yaml.safe_load(text)["tasks"][1] == other
    assert "    # at night\n" in text and "# the end" in text
    command = {**docs, "before_backup": "echo hi"}
    assert yaml.safe_load(apply(NOTES, "docs", command))["tasks"][1] == command


@pytest.mark.parametrize("name", ["no", "on", "1:30", "12", "null", "2026-01-01", "a: b", "~",
                                  "# x", "é's \"q\""])
@pytest.mark.parametrize("text", [
    NOTES, "tasks: []\n", "tasks:\n", "a: 1", "tasks: [{name: photos, dir_source: /x}]\n",
    "tasks:\n- {name: photos, dir_source: /x}\n", "tasks:\n-   dir_source: /x\n    name: photos",
])
def test_any_name_is_written_so_that_it_is_read_as_that_name(text, name):
    """#263"""
    before = yaml.safe_load(text).get("tasks") or []
    task = {"name": name, "dir_source": "/m", "excludes": ["no", "*.tmp"]}
    added = apply(text, None, task)
    assert yaml.safe_load(added)["tasks"] == [*before, task]
    assert yaml.safe_load(delete(added, name))["tasks"] == before
    if before:
        renamed = yaml.safe_load(apply(text, "photos", task))["tasks"]
        assert renamed == [task, *before[1:]]


def test_an_unknown_task_or_a_broken_file_is_refused():
    with pytest.raises(TaskNotFound):
        apply(CONFIG, "nothing", task_values(_form()))
    with pytest.raises(ValueError):
        apply("tasks: 3\n", None, task_values(_form()))


# --- the form's values --------------------------------------------------------------


def test_the_form_reads_a_task_and_writes_it_back_the_same():
    task = {"name": "db", "dir_source": "jan@pc:/srv/app", "excludes": ["a", "b"],
            "keep_large_files": ["vm/a b.img"],
            "before_backup": {"postgres": {"container": "app-db", "database": "app"}},
            "before_backup_timeout": 600, "schedule": {"cron": "0 2 * * *", "enabled": True},
            "sync_bandwidth_limit": "5M", "retention": {"monthly": 2, "yearly": 0},
            "stale_after_days": 3}
    values = form_values(task)
    assert values["source_kind"] == "remote" and values["source_login"] == "jan@pc"
    assert values["before_kind"] == "dump" and values["dump_container"] == "app-db"
    assert values["schedule_kind"] == "own"
    assert task_values(values) == {**task}


def test_a_command_a_switched_off_schedule_and_no_limit():
    task = {"name": "x", "dir_source": "/x", "before_backup": "echo hi",
            "schedule": {"cron": "0 5 * * *", "enabled": False}, "sync_bandwidth_limit": 0}
    values = form_values(task)
    assert (values["before_kind"], values["schedule_kind"]) == ("command", "none")
    again = task_values(values, current=task)
    assert again["before_backup"] == "echo hi"
    assert again["schedule"] == {"cron": "0 5 * * *", "enabled": False}
    assert again["sync_bandwidth_limit"] == 0


def test_a_task_switched_off_without_a_cron_of_its_own_takes_the_global_one():
    values = task_values(_form(schedule_kind="none"), current={}, global_cron="0 4 * * *")
    assert values["schedule"] == {"cron": "0 4 * * *", "enabled": False}


def test_a_value_of_the_wrong_kind_is_kept_for_the_checks():
    values = task_values(_form(stale_after_days="soon", before_kind="command",
                               before_command="x", before_timeout="12"))
    assert values["stale_after_days"] == "soon"
    assert values["before_backup_timeout"] == 12


def test_a_dump_takes_only_the_names_its_database_has():
    values = task_values(_form(before_kind="dump", dump_kind="sqlite", dump_file="/app.db",
                               dump_container="ignored"))
    assert values["before_backup"] == {"sqlite": {"file": "/app.db"}}


# --- the pages ----------------------------------------------------------------------


@pytest.fixture()
def config(app):
    path = app.config["CONFIG_PATH"]
    path.write_text(CONFIG)
    (path.parent / "data").mkdir()
    return path


def test_the_task_list(client, config):
    html = client.get("/tasks/").get_data(as_text=True)
    assert 'href="/tasks/photos/edit"' in html and 'href="/tasks/docs/edit"' in html
    assert "Global: 0 4 * * *" in html


def test_a_task_added_with_the_form(app, client, config):
    response = client.post("/tasks/save", data=_form(source_path=str(config.parent / "data")))
    assert response.headers["Location"] == "/tasks/"
    tasks = yaml.safe_load(config.read_text())["tasks"]
    assert tasks[-1] == {"name": "music", "dir_source": str(config.parent / "data")}
    assert config.read_text().startswith("# My backups\n")
    assert history.versions(config)[0]["source"] == "task_form"
    assert scheduler.get_scheduler().get_job("backup_task_music") is not None


def test_the_edit_form_shows_the_task(client, config):
    html = client.get("/tasks/docs/edit").get_data(as_text=True)
    assert 'value="jan@pc"' in html and 'value="/home/jan/docs"' in html
    assert '<option value="backup@nas">' in html          # a machine it knows
    assert client.get("/tasks/nothing/edit").status_code == 404


def test_a_task_named_no_is_saved(client, config):
    response = client.post("/tasks/save", data=_form(name="no"))
    assert response.headers["Location"] == "/tasks/"
    assert yaml.safe_load(config.read_text())["tasks"][-1]["name"] == "no"
    assert client.get("/tasks/no/edit").status_code == 200


def test_a_name_in_use_is_refused_as_the_editor_refuses_it(client, config):
    before = config.read_text()
    response = client.post("/tasks/save", data=_form(name="docs"))
    assert response.status_code == 422
    message = "Each task needs a name of its own; used more than once: docs."
    assert message in html.unescape(response.get_data(as_text=True))
    assert config.read_text() == before
    raw = yaml.safe_load(before)
    raw["tasks"].append({"name": "docs", "dir_source": "/x"})
    editor = client.post("/config/", data={"raw_yaml": yaml.dump(raw)})
    assert editor.status_code == 422 and message in html.unescape(editor.get_data(as_text=True))


def test_a_cron_expression_that_is_not_valid_is_refused(client, config):
    response = client.post("/tasks/save", data=_form(schedule_kind="own", cron="0 25 * * *"))
    assert response.status_code == 422
    assert "Task 'music': its schedule: the cron expression '0 25 * * *' is not valid" \
        in html.unescape(response.get_data(as_text=True))


def test_the_form_is_checked_as_it_is_typed(client, config):
    result = client.post("/tasks/check", data=_form(
        old_name="docs", name="laptop", source_kind="remote", source_login="jan@pc",
        source_path="/home/jan/docs", schedule_kind="own", cron="30 1 * * *")).get_json()
    assert result["errors"] == []
    notes = [n["text"] for n in result["notes"]]
    assert any(n.startswith("Renaming starts the task afresh as 'laptop'") for n in notes)
    assert any("no trusted host key for pc" in n for n in notes)
    assert len(result["next_runs"]) == 3
    assert re.match(r"[A-Z][a-z]{2} \d{4}-\d\d-\d\d 01:30 ", result["next_runs"][0])

    result = client.post("/tasks/check", data=_form(source_path="/not/there",
                                                    stale_after_days="0")).get_json()
    assert result["errors"] == ["Task 'music': stale_after_days must be a whole number "
                                "of days, 1 or more."]
    assert result["notes"][0]["text"].startswith('Folder not found: "/not/there"')
    assert "04:00" in result["next_runs"][0]             # the global schedule


def test_renaming_a_task_keeps_its_place_and_fields(client, config):
    form = _form(old_name="photos", name="pictures", source_path="/data/photos",
                 excludes="*.tmp")
    client.post("/tasks/save", data=form)
    tasks = yaml.safe_load(config.read_text())["tasks"]
    assert [t["name"] for t in tasks] == ["pictures", "docs"]
    assert tasks[0]["custom_field"] == "keep me"


def test_deleting_a_task_says_where_its_snapshots_stay(client, config):
    page = client.get("/tasks/docs/delete").get_data(as_text=True)
    assert "/backups/docs" in page and "backup@nas:/volume1/backups/docs" in page
    client.post("/tasks/docs/delete")
    assert [t["name"] for t in yaml.safe_load(config.read_text())["tasks"]] == ["photos"]
    assert "# the big disk" in config.read_text()


# --- the jobs follow the file -------------------------------------------------------


def test_a_save_in_the_editor_registers_the_jobs_again(client, config):
    raw = yaml.safe_load(config.read_text())
    raw["tasks"][0]["name"] = "pictures"
    client.post("/config/", data={"raw_yaml": yaml.dump(raw)})
    jobs = {j.id for j in scheduler.get_scheduler().get_jobs() if j.id.startswith("backup_task_")}
    assert jobs == {"backup_task_pictures", "backup_task_docs"}


def test_a_task_whose_own_schedule_is_removed_follows_the_global_one(app, client, config):
    raw = yaml.safe_load(config.read_text())
    raw["tasks"][1]["schedule"] = {"cron": "0 22 * * *", "enabled": True}
    config.write_text(yaml.dump(raw))
    scheduler.refresh_jobs(app)
    client.post("/tasks/save", data=_form(
        old_name="docs", name="docs", source_kind="remote", source_login="jan@pc",
        source_path="/home/jan/docs", schedule_kind="global"))
    job = scheduler.get_scheduler().get_job("backup_task_docs")
    assert job is not None and "hour='4'" in str(job.trigger)


def test_a_yaml_error_says_where_without_the_parsers_text(client, config):
    response = client.post("/config/", data={"raw_yaml": "tasks:\n  - name: [a\n"})
    page = html.unescape(response.get_data(as_text=True))
    assert response.status_code == 422
    assert "YAML syntax error on line 3, column 1" in page
    assert "while parsing" not in page


def test_the_tasks_page_offers_to_look_in_every_task(client, config):
    names = [t["name"] for t in yaml.safe_load(config.read_text())["tasks"]]
    html = client.get("/tasks/").get_data(as_text=True)
    assert 'id="look-start"' in html
    assert all(f"/tasks/{name}/look" in html for name in names)
    assert client.post("/tasks/nothing/look").status_code == 404
    assert client.post(f"/tasks/{names[0]}/look").json["failed"], "its folder is not there"
    raw = yaml.safe_load(config.read_text())
    config.write_text(yaml.dump({**raw, "tasks": []}))
    assert 'id="look-start"' not in client.get("/tasks/").get_data(as_text=True)
