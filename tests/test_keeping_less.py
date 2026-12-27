"""The retention in the forms, and the question before a save that keeps less (#337).

Covers:

- Which snapshots go by a new configuration and not by the one there is.
- The four numbers on the General page and in the task form: what they show and write.
- Every way to save asks first, names the snapshots and writes nothing until it is confirmed,
  and asks again when more would go than was confirmed.
- In a browser, with the accessibility tests: the question with the keyboard and on a phone.
"""

import html
import re
from datetime import date, timedelta

import pytest
import yaml

from backup_server.retention import RULES
from tests.test_accessibility import (  # noqa: F401 (fixtures)
    PHONE,
    STILL,
    _axe,
    _tab_to,
    chromium,
    demo,
    page,
)
from web import config_history as history
from web.keeping_less import removed
from web.more_settings import of_settings, of_task
from web.setup_state import mark_setup_complete

ONLY_DAYS = {"weekly": 0, "monthly": 0, "yearly": 0}
CONFIG = """\
dir_backup_local: {here}/local
dir_backup_remote: {here}/remote
schedule: {{cron: "0 4 * * *", enabled: true}}

# What stays
retention:
  # no weeks and so on
  weekly: 0
  monthly: 0
  yearly: 0

tasks:
  - name: photos
    dir_source: {here}/photos
  - name: letters
    dir_source: {here}/letters
    retention: {{daily: 3}}   # they do not change
"""


def _names(*days_back: int) -> list[str]:
    return sorted((date.today() - timedelta(days=d)).isoformat() for d in days_back)


def _text(response) -> str:
    return re.sub(r"\s+", " ", html.unescape(response.get_data(as_text=True)))


def _said(response) -> dict[str, list[str]]:
    """The snapshots that the page asks about, per task."""
    listed = re.search(r'id="removed-snapshots">(.*?)</ul>', _text(response))
    return {re.search(r"<strong>(.*?)</strong>", one)[1]: re.findall(r">(\d{4}-\d\d-\d\d),?<", one)
            for one in listed[1].split("</li>")[:-1]} if listed else {}


def _token(response) -> str:
    return re.search(r'name="confirmed" value="([^"]*)"', _text(response))[1]


@pytest.fixture
def config(app, tmp_path, monkeypatch):
    """Two tasks with snapshots of today and the 5 days before; photos keeps 7 days, letters 3."""
    for task in ("photos", "letters"):
        (tmp_path / task).mkdir()
        for name in _names(0, 1, 2) + (_names(3, 4, 5) if task == "photos" else []):
            (tmp_path / "local" / task / name).mkdir(parents=True)
    (tmp_path / "remote").mkdir()
    path = tmp_path / "backup_config.yml"
    path.write_text(CONFIG.format(here=tmp_path))
    monkeypatch.setitem(app.config, "CONFIG_PATH", path)
    with app.app_context():
        mark_setup_complete()
        yield path


@pytest.fixture
def web(app, config):
    return app.test_client()


# --- what goes ----------------------------------------------------------------------


def test_what_goes_is_what_the_new_numbers_do_not_keep_and_the_old_do(tmp_path):
    today = date(2026, 12, 16)
    names = ["2020-05-05", "2026-12-05", "2026-12-06", "2026-12-11", "2026-12-12",
             "2026-12-14", "2026-12-16"]
    for task in ("a", "b"):
        for name in names:
            (tmp_path / task / name).mkdir(parents=True)

    def config(policy: dict | None = None, *tasks: dict) -> dict:
        return {"dir_backup_local": str(tmp_path), "retention": policy or {},
                "tasks": list(tasks) or [{"name": "a"}, {"name": "b"}]}

    # 2020-05-05 and 2026-12-06 go by the numbers there are too, so not by the save
    assert removed(config(), config(), today) == []
    assert removed(config(), config({"daily": 3}), today) == [
        {"task": "a", "snapshots": ["2026-12-12"]}, {"task": "b", "snapshots": ["2026-12-12"]}]
    assert removed(config(), config({"daily": 60, "yearly": 20}), today) == []
    # Of one task only
    assert removed(config(), config(None, {"name": "a"}, {"name": "b", "retention": {
        "daily": 3}}), today) == [{"task": "b", "snapshots": ["2026-12-12"]}]
    # Of a task that was not there, no backup removes anything now
    assert removed(config(None, {"name": "b"}), config(), today) == [
        {"task": "a", "snapshots": ["2020-05-05", "2026-12-06"]}]


@pytest.mark.parametrize("then", [
    {}, {"dir_backup_local": None}, {"dir_backup_local": "/not/there", "tasks": [{"name": "a"}]},
    {"dir_backup_local": "/", "tasks": [{}, None, {"name": 3}]}])
def test_nothing_goes_without_a_store_or_a_task(then):
    assert removed({}, then) == []


# --- the numbers in the forms -------------------------------------------------------


def _fields(response) -> dict[str, tuple[str, str]]:
    """Per rule the value and the placeholder of its field."""
    return {rule: re.search(rf'name="keep_{rule}" value="([^"]*)" placeholder="([^"]*)"',
                            _text(response)).groups() for rule in RULES}


def test_an_empty_field_shows_the_number_that_counts(web):
    assert _fields(web.get("/general/")) == {
        "daily": ("", "7"), "weekly": ("0", "5"), "monthly": ("0", "13"), "yearly": ("0", "6")}
    assert _fields(web.get("/tasks/letters/edit")) == {
        "daily": ("3", "7"), "weekly": ("", "0"), "monthly": ("", "0"), "yearly": ("", "0")}
    assert _fields(web.get("/tasks/new"))["daily"] == ("", "7")


def _general(tmp_path, **fields) -> dict:
    return {"local_path": f"{tmp_path}/local", "remote_kind": "local",
            "remote_path": f"{tmp_path}/remote", "monthly_check": "on",
            "keep_daily": "", "keep_weekly": "0", "keep_monthly": "0", "keep_yearly": "0", **fields}


def _task(tmp_path, name: str, **fields) -> dict:
    return {"old_name": name, "name": name, "source_kind": "local",
            "source_path": f"{tmp_path}/{name}", "before_kind": "none", "schedule_kind": "global",
            "keep_daily": "3" if name == "letters" else "", "keep_weekly": "", "keep_monthly": "",
            "keep_yearly": "", **fields}


def test_a_save_writes_only_the_number_that_changed(web, config, tmp_path):
    before = config.read_text()
    assert web.post("/general/save", data=_general(tmp_path)).status_code == 302
    assert web.post("/tasks/save", data=_task(tmp_path, "letters")).status_code == 302
    assert config.read_text() == before
    assert web.post("/general/save", data=_general(tmp_path, keep_monthly="24")).status_code == 302
    assert config.read_text() == before.replace("  monthly: 0", "  monthly: 24")
    web.post("/tasks/save", data=_task(tmp_path, "letters", keep_yearly="2"))
    web.post("/tasks/save", data=_task(tmp_path, "photos", keep_daily="30"))
    tasks = yaml.safe_load(config.read_text())["tasks"]
    assert [t["retention"] for t in tasks] == [{"daily": 30}, {"daily": 3, "yearly": 2}]


def test_empty_fields_take_the_setting_out(web, config, tmp_path):
    empty = dict.fromkeys((f"keep_{rule}" for rule in RULES), "")
    web.post("/tasks/save", data=_task(tmp_path, "letters", **empty))
    web.post("/general/save", data=_general(tmp_path, **empty))
    assert "retention" not in config.read_text().replace("# What stays", "")


@pytest.mark.parametrize("value", ["0", "-1", "a week"])
def test_a_wrong_number_is_refused_and_opens_the_folded_part(web, config, tmp_path, value):
    before = config.read_text()
    for url, form in (("/general", _general(tmp_path)), ("/tasks", _task(tmp_path, "letters"))):
        form["keep_daily"] = value
        checked = web.post(f"{url}/check", data=form).get_json()
        assert checked["more"]["wrong"] and "daily must be a whole number of 1" in str(checked)
        saved = web.post(f"{url}/save", data=form)
        assert saved.status_code == 422 and _fields(saved)["daily"][0] == value
    assert config.read_text() == before


def test_a_form_that_cannot_show_a_setting_does_not_drop_it(web, config, tmp_path):
    config.write_text(config.read_text().replace("  yearly: 0", "  yearly: 0\n  hourly: 3"))
    saved = web.post("/general/save", data=_general(tmp_path))
    assert saved.status_code == 422 and "retention has no setting 'hourly'" in _text(saved)


def test_the_closed_part_names_the_numbers(app):
    with app.test_request_context():
        assert of_task({"keep_daily": "1", "keep_yearly": "0"}) == "Keeps 1 day, 0 years"
        assert of_task({"keep_weekly": "x"}) == "Keeps x"
        assert of_settings({"monthly_check": "on", "keep_daily": "7", "keep_monthly": "24"}) \
            == "Keeps 24 months"


# --- the question before a save -----------------------------------------------------


def _ways(config, tmp_path) -> dict[str, tuple[str, dict]]:
    """Each way to save that photos keeps 2 days."""
    less = config.read_text().replace("/photos\n", "/photos\n    retention: {daily: 2}\n")
    return {
        "the task form": ("/tasks/save", _task(tmp_path, "photos", keep_daily="2")),
        "the editor": ("/config/", {"raw_yaml": less}),
        "the editor of the wizard": ("/config/?next=setup.step_config", {"raw_yaml": less}),
    }


@pytest.mark.parametrize("way", ["the task form", "the editor", "the editor of the wizard"])
def test_each_way_to_save_asks_first(web, config, tmp_path, way):
    url, form = _ways(config, tmp_path)[way]
    before = config.read_text()
    asked = web.post(url, data=form)
    assert asked.status_code == 422 and _said(asked) == {"photos": _names(2, 3, 4, 5)}
    assert "photos</strong>, 4 snapshots:" in _text(asked)
    assert _text(asked).count('type="submit" class="btn btn-warning"') == 1
    assert 'class="btn btn-primary"' not in _text(asked).split("<main")[1]
    assert config.read_text() == before and not history.versions(config)
    saved = web.post(url, data={**form, "confirmed": _token(asked)})
    assert saved.status_code == 302
    assert yaml.safe_load(config.read_text())["tasks"][0]["retention"] == {"daily": 2}
    # Nothing went at the save itself
    assert len(list((tmp_path / "local" / "photos").iterdir())) == 6


def test_the_general_page_asks_for_every_task_and_again_after_a_change(web, config, tmp_path):
    before = config.read_text()
    asked = web.post("/general/save", data=_general(tmp_path, keep_daily="4"))
    assert re.search(r'<details [^>]*id="more-settings" open', _text(asked))   # to change them
    assert _said(asked) == {"photos": _names(4, 5)}      # letters has a number of its own
    more = web.post("/general/save", data=_general(tmp_path, keep_daily="1",
                                                   confirmed=_token(asked)))
    assert more.status_code == 422 and _said(more) == {"photos": _names(1, 2, 3, 4, 5)}
    assert config.read_text() == before
    form = _general(tmp_path, keep_daily="1", confirmed=_token(more))
    assert web.post("/general/save", data=form).status_code == 302


def test_another_store_and_keeping_less_are_asked_together(web, config, tmp_path):
    (tmp_path / "local").rename(tmp_path / "other")
    form = _general(tmp_path, keep_daily="4", local_path=f"{tmp_path}/other")
    asked = web.post("/general/save", data=form)
    assert _said(asked) == {"photos": _names(4, 5)} and "they are not moved" in _text(asked)
    assert "Save both changes" in _text(asked)
    store = f"{tmp_path}/other | {tmp_path}/remote"
    assert web.post("/general/save", data={**form, "confirmed": store}).status_code == 422
    assert web.post("/general/save", data={**form, "confirmed": _token(asked)}).status_code == 302


def test_keeping_more_or_the_same_asks_nothing(web, config, tmp_path):
    for fields in ({"keep_daily": "60"}, {"keep_daily": "6"}):
        assert web.post("/general/save", data=_general(tmp_path, **fields)).status_code == 302
    assert web.post("/tasks/save", data=_task(tmp_path, "photos", excludes="x")).status_code == 302


def test_putting_a_version_back_asks_with_the_snapshots(web, config, tmp_path):
    first = config.read_text().replace("  weekly", "  daily: 2\n  weekly")
    history.write_config(config, first, "editor")
    old = history.versions(config)[0]["id"]
    history.write_config(config, first.replace("  daily: 2\n", ""), "editor")
    shown = web.get(f"/config/history/{old}")
    assert _said(shown) == {"photos": _names(2, 3, 4, 5)}
    assert "Put this version back" not in _text(shown)
    before = config.read_text()
    asked = web.post(f"/config/history/{old}/restore")
    assert asked.status_code == 422 and _said(asked) == _said(shown)
    assert config.read_text() == before
    web.post(f"/config/history/{old}/restore", data={"confirmed": _token(shown)})
    assert config.read_text() == first


def test_a_task_that_comes_back_with_fewer_is_asked_about(web, config, tmp_path):
    web.post("/tasks/photos/delete")
    form = _task(tmp_path, "photos", old_name="", keep_daily="3")
    assert _said(web.post("/tasks/save", data=form)) == {"photos": _names(3, 4, 5)}
    assert web.post("/tasks/save", data={**form, "keep_daily": "6"}).status_code == 302


def test_a_mistake_put_right_is_compared_with_the_last_version(web, config):
    good = config.read_text()
    history.write_config(config, good, "editor")
    less = good.replace("  weekly", "  daily: 2\n  weekly", 1)
    for broken in ("tasks: [", "retention: 3\ntasks:"):
        config.write_text(good.replace("tasks:", broken))
        assert web.post("/config/", data={"raw_yaml": good}).status_code == 302
        config.write_text(good.replace("tasks:", broken))
        assert _said(web.post("/config/", data={"raw_yaml": less})) \
            == {"photos": _names(2, 3, 4, 5)}


def test_the_forms_say_it_as_it_is_typed(web, config, tmp_path):
    for url, form in (("/general", _general(tmp_path)), ("/tasks", _task(tmp_path, "photos"))):
        assert web.post(f"{url}/check", data=form).get_json()["notes"] == []
        notes = web.post(f"{url}/check", data={**form, "keep_daily": "5"}).get_json()["notes"]
        assert [n["text"] for n in notes] == [
            "photos: the next backup removes 1 snapshot. You see which before it is saved."]
        # Not again below the question itself, unless something else goes
        asked = web.post(f"{url}/save", data={**form, "keep_daily": "5"})
        assert "You see which" not in _text(asked)
        form["asked"] = re.search(r'name="asked" value="(\w+)"', _text(asked))[1]
        for days, said in (("5", 0), ("4", 1)):
            notes = web.post(f"{url}/check", data={**form, "keep_daily": days}).get_json()["notes"]
            assert len(notes) == said


# --- in a browser -------------------------------------------------------------------


@pytest.mark.accessibility
@pytest.mark.parametrize("address", ["/general/", "/tasks/documents/edit"])
def test_the_question_with_the_keyboard_on_a_phone(page, demo, address):  # noqa: F811
    page.set_viewport_size(PHONE)
    page.goto(demo.base + address)
    page.add_style_tag(content=STILL)
    _tab_to(page, "#more-settings > summary")
    page.keyboard.press("Enter")
    _tab_to(page, "#keep-daily")
    page.keyboard.type("1")
    page.wait_for_selector("[data-checks][aria-live=polite] .alert-warning")
    with page.expect_navigation():
        page.keyboard.press("Enter")
    page.add_style_tag(content=STILL)
    assert page.locator("#removed-snapshots li").count() >= 1
    # The button that saves has the focus, and says what it is about
    focus = "document.activeElement"
    assert page.evaluate(f"{focus}.textContent.trim()") == "Save and keep less"
    assert page.evaluate(f"document.getElementById({focus}.getAttribute('aria-describedby'))"
                         ".textContent").count("Nothing brings them back") == 1
    assert _axe(page) == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("Tab")
    with page.expect_navigation():
        page.keyboard.press("Enter")                 # Cancel
    assert page.locator("#keep-daily").input_value() == "" if address == "/general/" \
        else page.url.endswith("/tasks/")


@pytest.mark.accessibility
def test_the_question_in_the_editor(page, demo):  # noqa: F811
    page.goto(demo.base + "/config/")
    page.evaluate("() => document.querySelector('.CodeMirror').CodeMirror"
                  ".replaceRange('retention: {daily: 1}\\n', {line: 0, ch: 0})")
    with page.expect_navigation():
        page.click("#editor-form button.btn-primary")
    page.add_style_tag(content=STILL)
    assert page.locator("#removed-snapshots li").count() >= 2
    assert "retention: {daily: 1}" in page.evaluate(
        "() => document.querySelector('.CodeMirror').CodeMirror.getValue()")
    assert _axe(page) == []
