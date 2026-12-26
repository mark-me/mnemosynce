"""Shorter forms (#349): what is rarely set is folded, in the task form and on the General page.

What the closed part says for each field in it, when it opens by itself, and that a save does
not depend on it. The last part looks at the forms in a browser, and runs with the accessibility
tests.
"""

import html
import re

import pytest
import yaml

from tests.test_accessibility import (  # noqa: F401 (fixtures)
    PHONE,
    STILL,
    _axe,
    _tab_to,
    chromium,
    demo,
    page,
)
from tests.test_general_page import FORM as GENERAL
from tests.test_general_page import config as _general_config  # noqa: F401
from tests.test_task_form import _form
from web.more_settings import GENERAL_FIELDS, TASK_FIELDS, is_wrong, of_settings, of_task

STANDARD = "Everything as standard"

# --- what the closed part says ------------------------------------------------------

# Per form and field: a value, and what the closed part says about it
TASK = [
    ("sync_bandwidth_limit", "5M", "Speed limit 5M"),
    ("sync_bandwidth_limit", "0", "No speed limit"),        # the limit for all tasks does not count
    ("sync_bandwidth_limit", "fast", "Speed limit fast"),
    ("stale_after_days", "1", "Late after 1 day"),
    ("stale_after_days", "3", "Late after 3 days"),
    ("stale_after_days", "abc", "Late after, in days: abc"),
]
SETTINGS = [
    ("store_warning_days", "30", "Warns 30 days before the store is full"),
    ("store_warning_days", "14", STANDARD),
    ("store_warning_days", "x", "Warn before the local store is full, in days: x"),
    ("sync_bandwidth_limit", "500K", "Speed limit 500K"),
    ("sync_bandwidth_limit", "0", STANDARD),
    ("monthly_check", "", "No monthly check"),
]


@pytest.mark.parametrize("field, value, says", TASK)
def test_the_closed_part_of_a_task_names_what_is_set(app, field, value, says):
    with app.test_request_context():
        assert of_task(_form()) == STANDARD
        assert of_task(_form(**{field: value})) == says


@pytest.mark.parametrize("field, value, says", SETTINGS)
def test_the_closed_part_of_the_general_page_names_what_is_set(app, field, value, says):
    with app.test_request_context():
        assert of_settings(GENERAL) == STANDARD
        assert of_settings({**GENERAL, field: value}) == says


def test_several_are_named_together(app):
    with app.test_request_context():
        assert of_task(_form(sync_bandwidth_limit="5M", stale_after_days="3")) \
            == "Speed limit 5M · Late after 3 days"


def test_only_an_error_about_a_field_in_it_is_in_it():
    def written(form):
        return "", [text for name, text in (("name", "no name"), ("limit", "bad limit"))
                    if form.get(name) == "bad"]

    for form, wrong in (({"name": "bad"}, False), ({"limit": "bad"}, True),
                        ({"name": "bad", "limit": "bad"}, True), ({}, False)):
        assert is_wrong(("limit",), form, written(form)[1], written) is wrong


# --- on the pages -------------------------------------------------------------------


def _folded(response) -> tuple[bool, str, str]:
    """Whether the part is open, what it says, and what is in it."""
    text = html.unescape(response.get_data(as_text=True))
    (attributes, inside), = re.findall(
        r'<details [^>]*id="more-settings"([^>]*)>(.*?)</details>', text, re.S)
    says = re.search(r"data-more-text>(.*?)</span>", inside, re.S)[1]
    return "open" in attributes, says, inside


@pytest.fixture
def config(_general_config, monkeypatch):  # noqa: F811
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda app: True)
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    return _general_config


@pytest.mark.parametrize("address, fields", [("/tasks/new", TASK_FIELDS),
                                             ("/general/", GENERAL_FIELDS)])
def test_the_part_is_closed_and_holds_its_fields(client, config, address, fields):
    is_open, says, inside = _folded(client.get(address))
    assert not is_open and says == STANDARD
    assert tuple(re.findall(r'<input [^>]*name="(\w+)"', inside)) == fields


@pytest.mark.parametrize("address, form, bad, elsewhere", [
    ("/tasks", _form(), {"stale_after_days": "abc"}, {"name": ""}),
    ("/tasks", _form(), {"sync_bandwidth_limit": "fast"}, {"source_path": ""}),
    ("/general", GENERAL, {"store_warning_days": "0"}, {"email_report": ""}),
    ("/general", GENERAL, {"sync_bandwidth_limit": "fast"}, {"local_path": ""}),
])
def test_an_error_in_it_opens_it(client, config, address, form, bad, elsewhere):
    before = config.read_text()
    for changed, wrong in ((bad, True), (elsewhere, False), (bad | elsewhere, True)):
        checked = client.post(f"{address}/check", data=form | changed).get_json()
        assert checked["errors"] and checked["more"]["wrong"] is wrong, changed
        saved = client.post(f"{address}/save", data=form | changed)
        assert saved.status_code == 422 and _folded(saved)[0] is wrong, changed
    assert config.read_text() == before


def test_the_check_says_what_is_set_as_it_is_typed(client, config):
    more = client.post("/tasks/check", data=_form(stale_after_days="3")).get_json()["more"]
    assert more == {"text": "Late after 3 days", "wrong": False}
    more = client.post("/general/check", data={**GENERAL, "monthly_check": ""}).get_json()["more"]
    assert more == {"text": "No monthly check", "wrong": False}


def test_what_is_set_in_it_is_saved(client, config):
    client.post("/tasks/save", data=_form(sync_bandwidth_limit="0", stale_after_days="3"))
    client.post("/general/save", data={**GENERAL, "store_warning_days": "30",
                                       "sync_bandwidth_limit": "5M", "monthly_check": ""})
    saved = yaml.safe_load(config.read_text())
    assert saved["tasks"][0]["sync_bandwidth_limit"] == 0
    assert saved["tasks"][0]["stale_after_days"] == 3
    assert (saved["store_warning_days"], saved["sync_bandwidth_limit"], saved["monthly_check"]) \
        == (30, "5M", False)
    assert _folded(client.get("/tasks/music/edit"))[1] == "No speed limit · Late after 3 days"


# --- in a browser -------------------------------------------------------------------

LAPTOP = {"width": 1440, "height": 900}
# The same font on every machine, so a line is as long everywhere
FONT = "body, button, input, textarea { font-family: 'Liberation Sans', Arial !important; }"
FORMS = ["/tasks/new", "/tasks/nextcloud/edit", "/general/", "/setup/tasks/new", "/setup/stores"]


@pytest.mark.accessibility
def test_a_new_task_fits_on_the_screen_of_a_laptop_and_needs_nothing_folded(page, demo):  # noqa: F811
    page.set_viewport_size(LAPTOP)
    page.goto(demo.base + "/tasks/new")
    page.add_style_tag(content=FONT)
    page.wait_for_selector("#form-errors")            # nothing was filled in
    page.fill("#name", "letters")
    page.fill("#source-path", "/")
    page.wait_for_selector("#form-errors", state="detached")
    assert page.locator("#next-runs").is_visible()
    assert not page.evaluate("() => document.getElementById('more-settings').open")
    bottom = page.locator("#task-form button.btn-primary").bounding_box()
    assert bottom["y"] + bottom["height"] <= LAPTOP["height"]


@pytest.mark.accessibility
def test_each_hint_is_one_line(page, demo):  # noqa: F811
    wrong = []
    page.set_viewport_size(LAPTOP)
    for language in ("nl", "en"):
        page.goto(demo.base + "/general/")
        page.click("#language > button")
        page.click(f"#language button[lang={language}]")
        page.wait_for_selector(f"html[lang={language}]")
        for address in FORMS:
            demo.state("wizard-tasks" if "setup" in address else "")
            page.goto(demo.base + address)
            page.add_style_tag(content=FONT)
            page.evaluate("() => document.querySelectorAll('details').forEach("
                          "d => { d.open = true; })")
            wrong += [f"{language} {address}: {text}" for text in page.evaluate(
                """() => [...document.querySelectorAll('form[data-check-url] .form-text')]
                  .filter(el => el.checkVisibility()
                    && el.getBoundingClientRect().height > 1.6 * parseFloat(
                      getComputedStyle(el).lineHeight))
                  .map(el => el.textContent.trim())""")]
    demo.state("")
    assert not wrong, "\n" + "\n".join(wrong)


@pytest.mark.accessibility
def test_the_folded_part_with_the_keyboard_on_a_phone(page, demo):  # noqa: F811
    page.set_viewport_size(PHONE)
    page.goto(demo.base + "/tasks/nextcloud/edit")
    page.add_style_tag(content=STILL)
    more = page.locator("#more-settings")
    assert _axe(page) == []                           # closed; test_page looks at it open
    _tab_to(page, "#more-settings > summary")
    page.keyboard.press("Enter")
    _tab_to(page, "#stale-after")
    page.keyboard.type("x")
    page.wait_for_selector("#form-errors")
    _tab_to(page, "#more-settings > summary")
    page.keyboard.press("Enter")                      # closed, and it stays so
    page.wait_for_timeout(600)
    assert more.get_attribute("open") is None
    assert "Late after, in days: x" in more.locator("summary").inner_text()
    page.evaluate("""() => { const el = document.getElementById('bandwidth');
      el.value = 'fast'; el.dispatchEvent(new Event('input', {bubbles: true})); }""")
    page.wait_for_selector("#more-settings[open]")    # another error in it
    assert page.locator("[data-checks][aria-live=polite] #form-errors li").count() == 2


@pytest.mark.accessibility
def test_a_link_to_a_field_in_it_opens_it(page, demo):  # noqa: F811
    page.goto(demo.base + "/general/#store-warning-days")
    page.wait_for_selector("#more-settings[open]")
    assert page.locator("#store-warning-days").is_visible()
