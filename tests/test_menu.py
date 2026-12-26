"""The menu (#372): what it holds and in what order, the page it marks, and what the page of the
configuration file says about itself."""

import html
import re

import pytest

from tests.test_accessibility import (  # noqa: F401 (fixtures)
    PHONE,
    STILL,
    _axe,
    _tab_to,
    chromium,
    demo,
    page,
)
from web.setup_state import get_setup_status

LOOKING = ["Dashboard", "Progress", "History", "Snapshots"]
SETTINGS = ["General", "Tasks", "Schedule", "Machines", "---", "Earlier settings",
            "Move to another server", "---", "For advanced users", "Configuration file (YAML)"]
# Per address, what the menu marks: the item itself, and whether it is one of Settings
MARKS = {
    "/dashboard/": ("Dashboard", False), "/dashboard/space/docs": ("Dashboard", False),
    "/progress/": ("Progress", False),
    "/dashboard/history": ("History", False), "/dashboard/history/docs": ("History", False),
    "/snapshots/": ("Snapshots", False),
    "/general/": ("General", True), "/tasks/": ("Tasks", True), "/tasks/new": ("Tasks", True),
    "/schedule/": ("Schedule", True), "/machines/": ("Machines", True),
    "/config/history/": ("Earlier settings", True), "/transfer/": ("Move to another server", True),
    "/config/": ("Configuration file (YAML)", True),
}


@pytest.fixture
def ready(app, monkeypatch):
    """The setup is finished, so the pages show their usual menu."""
    app.config["CONFIG_PATH"].write_text(
        "dir_backup_local: /backups\ndir_backup_remote: /copy\n"
        "tasks: [{name: docs, dir_source: /docs}]\n")
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    status = get_setup_status(app)
    monkeypatch.setattr("web.setup_state.get_setup_status",
                        lambda app: {**status, "complete": True})


def _text(piece: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", piece)).split())


def _menu(text: str) -> str:
    start = text.index('<ul class="navbar-nav me-auto')
    return text[start:text.index("Right side", start)]


def test_what_you_look_at_is_in_the_menu_and_what_you_set_up_under_settings(client, ready):
    menu = _menu(client.get("/dashboard/").get_data(as_text=True))
    looking, settings = menu.split('id="settings-menu"')
    items = re.findall(r'<a class="nav-link [^>]*href="(/[^"]*)">(.*?)</a>', looking, re.S)
    assert [_text(name).removesuffix(" A backup is running") for _, name in items] == LOOKING
    assert ["---" if "<hr" in item else _text(item)
            for item in re.findall(r"<li>(.*?)</li>", settings, re.S)] == SETTINGS


@pytest.mark.parametrize("address", MARKS)
def test_the_menu_marks_the_page_you_are_on(client, ready, address):
    response = client.get(address)
    assert response.status_code == 200
    menu = _menu(response.get_data(as_text=True))
    (marked,) = re.findall(r'<a [^>]*aria-current="page"[^>]*>(.*?)</a>', menu, re.S)
    name, in_settings = MARKS[address]
    assert _text(marked).removesuffix(" A backup is running") == name
    toggle = re.search(r'class="nav-link dropdown-toggle([^"]*)"', menu)[1]
    assert ("active" in toggle) is in_settings


def test_the_file_says_which_pages_write_it(client, ready):
    text = client.get("/config/").get_data(as_text=True)
    about = text.split('id="about-the-file"')[1].split("</p>")[0]
    assert re.findall(r'href="([^"]+)"', about) == ["/general/", "/tasks/", "/schedule/"]
    assert "do not need to edit it" in _text(about)


@pytest.mark.parametrize("address", ["/general/", "/tasks/", "/config/history/"])
def test_no_button_of_a_form_leads_to_the_file(client, ready, address):
    text = client.get(address).get_data(as_text=True)
    assert 'href="/config/"' in _menu(text)
    assert 'href="/config/"' not in text.replace(_menu(text), "")


@pytest.mark.accessibility
def test_the_settings_open_with_the_keyboard_on_a_phone(page, demo):  # noqa: F811
    page.set_viewport_size(PHONE)
    page.goto(demo.base + "/dashboard/")
    page.add_style_tag(content=STILL)
    _tab_to(page, ".navbar-toggler")
    page.keyboard.press("Enter")
    page.wait_for_selector("#navbarMain.show")
    _tab_to(page, ".dropdown-toggle:has(.bi-gear)")
    page.keyboard.press("Enter")
    page.wait_for_selector("#settings-menu.show")
    assert _axe(page) == []
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    _tab_to(page, "#settings-menu a[href='/schedule/']")
    page.keyboard.press("Enter")
    page.wait_for_url("**/schedule/")
