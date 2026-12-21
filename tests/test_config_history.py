"""The history of the configuration (#109)."""

import threading

import pytest
import yaml

from web import config_history as history


def _valid(**extra) -> str:
    return yaml.dump({"dir_backup_local": "/l", "dir_backup_remote": "/r",
                      "email_sender": "a@x", "email_report": "a@x",
                      "tasks": [{"name": "t", "dir_source": "/s"}], **extra}, sort_keys=False)


# --- keeping versions ---------------------------------------------------------------


def test_every_write_is_kept_with_where_it_came_from(tmp_path):
    config = tmp_path / "backup_config.yml"
    history.write_config(config, "a: 1\n", "editor")
    history.write_config(config, "a: 2\n", "schedule")
    assert config.read_text() == "a: 2\n"
    found = history.versions(config)
    assert [v["source"] for v in found] == ["schedule", "editor"]     # newest first
    assert [v["label"] for v in found] == ["Schedule page", "Configuration editor"]
    assert found[0]["time"] >= found[1]["time"]
    assert history.read_version(config, found[1]["id"]) == "a: 1\n"


def test_a_version_is_a_plain_file_next_to_the_configuration(tmp_path):
    config = tmp_path / "backup_config.yml"
    history.write_config(config, "a: 1\n", "editor")
    [kept] = (tmp_path / "config_history").iterdir()
    assert kept.name.endswith("-editor.yml") and kept.read_text() == "a: 1\n"


def test_the_file_found_before_the_first_write_is_kept(tmp_path):
    config = tmp_path / "backup_config.yml"
    config.write_text("a: 0\n")
    history.write_config(config, "a: 1\n", "editor")
    assert [v["source"] for v in history.versions(config)] == ["editor", "found"]


def test_a_change_outside_mnemosynce_is_kept_before_the_next_write(tmp_path):
    config = tmp_path / "backup_config.yml"
    history.write_config(config, "a: 1\n", "editor")
    config.write_text("a: 1\nb: 2\n")                  # edited on the server
    history.write_config(config, "a: 3\n", "editor")
    found = history.versions(config)
    assert [v["source"] for v in found] == ["editor", "outside", "editor"]
    assert history.read_version(config, found[1]["id"]) == "a: 1\nb: 2\n"


def test_a_write_without_a_change_adds_no_version(tmp_path):
    config = tmp_path / "backup_config.yml"
    history.write_config(config, "a: 1\n", "editor")
    history.write_config(config, "a: 1\n", "schedule")
    history.keep_outside_change(config)
    assert len(history.versions(config)) == 1


def test_versions_stay_in_order_when_written_at_once(tmp_path):
    config = tmp_path / "backup_config.yml"
    threads = [threading.Thread(target=history.write_config,
                                args=(config, f"a: {i}\n", "editor")) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    found = history.versions(config)
    assert len(found) == 20 and len({v["id"] for v in found}) == 20
    # The newest version is the file as it is
    assert history.read_version(config, found[0]["id"]) == config.read_text()


def test_an_unknown_source_or_version_is_refused(tmp_path):
    config = tmp_path / "backup_config.yml"
    with pytest.raises(ValueError):
        history.write_config(config, "a: 1\n", "somewhere")
    assert history.read_version(config, "../backup_config") is None
    assert history.read_version(config, "20261221-000000-000000-editor") is None


def test_the_change_is_shown_as_lines():
    change = history.change("a: 1\n---\nb: 2\n", "a: 1\nb: 3\n")
    assert {"kind": "removed", "text": "---"} in change
    assert {"kind": "removed", "text": "b: 2"} in change
    assert {"kind": "added", "text": "b: 3"} in change
    assert history.change("a: 1\n", "a: 1\n") == []
    far = history.change("\n".join(map(str, range(20))),
                         "\n".join(["x", *map(str, range(1, 19)), "y"]))
    assert {"kind": "skip", "text": "…"} in far


# --- every save from the web UI -----------------------------------------------------


def test_a_save_in_the_editor_is_kept(app, client):
    client.post("/config/", data={"raw_yaml": _valid()})
    assert [v["source"] for v in history.versions(app.config["CONFIG_PATH"])] == \
        ["editor", "found"]


def test_a_save_in_the_setup_wizard_is_kept_as_such(app, client):
    client.post("/config/?next=setup.step_config", data={"raw_yaml": _valid()})
    assert history.versions(app.config["CONFIG_PATH"])[0]["source"] == "setup"


def test_a_refused_save_keeps_nothing(app, client):
    response = client.post("/config/", data={"raw_yaml": "tasks: [unclosed"})
    assert response.status_code == 422
    assert history.versions(app.config["CONFIG_PATH"]) == []


def test_the_schedule_page_is_kept(app, client):
    client.post("/schedule/save", data={"cron": "0 3 * * *", "enabled": "on"})
    client.post("/schedule/remove", data={})
    sources = [v["source"] for v in history.versions(app.config["CONFIG_PATH"])]
    assert sources == ["schedule", "schedule", "found"]


# --- the history page ---------------------------------------------------------------


def test_the_history_page_lists_each_version_with_its_change(app, client):
    client.post("/config/", data={"raw_yaml": _valid()})
    client.post("/config/", data={"raw_yaml": _valid(monthly_check=False)})
    html = client.get("/config/history/").get_data(as_text=True)
    assert html.count('class="card shadow-sm mb-2 config-version"') == 3
    assert "monthly_check: false</span>" in html
    assert "As it was before the history began" in html
    assert html.count(">Back to this version</a>") == 2   # not on the current one
    assert 'href="/config/history/"' in client.get("/config/").get_data(as_text=True)


def test_the_history_page_keeps_a_change_outside_first(app, client):
    client.post("/config/", data={"raw_yaml": _valid()})
    app.config["CONFIG_PATH"].write_text(_valid(monthly_check=False))
    html = client.get("/config/history/").get_data(as_text=True)
    assert "Changed outside Mnemosynce" in html


def test_going_back_shows_the_change_and_is_a_save(app, client):
    config = app.config["CONFIG_PATH"]
    client.post("/config/", data={"raw_yaml": _valid()})
    client.post("/config/", data={"raw_yaml": _valid(monthly_check=False)})
    old = history.versions(config)[1]["id"]
    page = client.get(f"/config/history/{old}").get_data(as_text=True)
    assert "monthly_check: false</span>" in page and "Put this version back" in page
    response = client.post(f"/config/history/{old}/restore")
    assert response.headers["Location"] == "/config/history/"
    assert config.read_text() == _valid()
    found = history.versions(config)
    assert found[0]["source"] == "restore" and len(found) == 4
    assert history.read_version(config, found[0]["id"]) == _valid()


def test_a_version_that_fails_the_checks_cannot_be_put_back(app, client):
    config = app.config["CONFIG_PATH"]
    history.write_config(config, "tasks: [unclosed\n", "editor")     # as if from outside
    client.post("/config/", data={"raw_yaml": _valid()})
    broken = history.versions(config)[1]["id"]
    page = client.get(f"/config/history/{broken}").get_data(as_text=True)
    assert "no longer passes the checks" in page and "YAML syntax error" in page
    assert "Put this version back" not in page
    client.post(f"/config/history/{broken}/restore")
    assert config.read_text() == _valid()                            # nothing written
    editor = client.get(f"/config/history/{broken}/open").get_data(as_text=True)
    assert "tasks: [unclosed" in editor
    assert config.read_text() == _valid()


def test_an_unknown_version_is_not_found(client):
    assert client.get("/config/history/nothing").status_code == 404
    assert client.post("/config/history/20261221-000000-000000-editor/restore").status_code == 404
