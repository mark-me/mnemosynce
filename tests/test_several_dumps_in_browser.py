"""More than one dump on the task form, in a browser (#322): "Add another" and "Remove", with the
keyboard, where the focus goes, and what a save then writes.

``test_several_dumps.py`` has the values of the form. These run with the accessibility tests, which
have Chromium, and are skipped or fail without it as they do.
"""

import pytest
import yaml

from tests.test_accessibility import _axe
from tests.test_connections_in_browser import finished  # noqa: F401 (fixture)
from tests.test_first_setup import LOGIN, chromium, new_server  # noqa: F401 (fixtures)

pytestmark = pytest.mark.accessibility


@pytest.fixture
def form(new_server, chromium, finished):  # noqa: F811
    """The form of a task without anything before its backup, and what reads its
    ``before_backup`` in the file. An error in a script fails the test."""
    base, data = new_server
    config = data / "backup_config.yml"
    (data / "apps").mkdir()
    config.write_text(f"dir_backup_local: {data}/local\ndir_backup_remote: {data}/remote\n"
                      f"tasks:\n  - name: Apps\n    dir_source: {data}/apps\n")
    # Without Bootstrap's transitions: axe would measure a colour that is still changing
    page = chromium.new_context(base_url=base, locale="en-GB",
                                reduced_motion="reduce").new_page()
    page.set_default_timeout(15_000)
    problems = []
    page.on("pageerror", lambda exc: problems.append(str(exc)))
    page.goto("/login")
    page.fill("input[name=username]", LOGIN[0])
    page.fill("input[name=password]", LOGIN[1])
    page.click("main button[type=submit]")
    page.wait_for_url(lambda url: "/login" not in url)
    page.goto("/tasks/Apps/edit")
    yield page, lambda: yaml.safe_load(config.read_text())["tasks"][0].get("before_backup")
    assert problems == []


def _focus(page) -> str:
    return page.evaluate("document.activeElement.id")


def _numbers(page) -> list[str]:
    return page.locator("#before-blocks [data-number]:visible").all_inner_texts()


def _save(page) -> None:
    page.click("#task-form button[type=submit]")
    page.wait_for_url("**/tasks/")


def test_add_and_remove_with_the_keyboard(form):
    page, before = form
    add = page.locator("#add-before button")
    assert not add.is_visible(), "with nothing yet, there is no other one"
    page.focus("#before-none")
    page.keyboard.press("ArrowRight")
    assert _focus(page) == "before-dump" and add.is_visible() and _numbers(page) == []
    page.fill("#dump-container", "shop-db")
    page.fill("#dump-database", "shop")

    add.focus()
    page.keyboard.press("Enter")
    assert _focus(page) == "before-dump-2" and _numbers(page) == ["1", "2"]
    assert not page.is_visible("label[for=before-none]"), "Remove takes the place of Nothing"
    page.select_option("#dump-kind-2", "sqlite")
    assert page.is_visible("#dump-file-2") and not page.is_visible("#dump-container-2")
    assert page.is_visible("#dump-container"), "each has the names of its own database"
    page.fill("#dump-file-2", "/srv/notes.db")

    add.focus()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    third = page.get_by_role("group", name="Number 3", exact=True)
    third.get_by_label("Command", exact=True).fill("echo hi")
    assert _axe(page) == []
    _save(page)
    assert before() == [{"postgres": {"container": "shop-db", "database": "shop"}},
                        {"sqlite": {"file": "/srv/notes.db"}}, "echo hi"]

    page.goto("/tasks/Apps/edit")
    page.focus("#before-remove")
    page.keyboard.press("Enter")
    assert _focus(page) == "before-dump-2" and _numbers(page) == ["1", "2"]
    # A new one gets a number that was not used yet
    add.click()
    page.select_option("#dump-kind-4", "redis")
    page.fill("#dump-container-4", "cache")
    page.click("#before-remove-3")
    assert _focus(page) == "before-dump-4"
    _save(page)
    assert before() == [{"sqlite": {"file": "/srv/notes.db"}}, {"redis": {"container": "cache"}}]

    page.goto("/tasks/Apps/edit")
    page.click("#before-remove-2")
    assert _focus(page) == "before-dump" and _numbers(page) == []
    page.click("label[for=before-none]")
    assert not add.is_visible() and not page.is_visible("#before-timeout")
    _save(page)
    assert before() is None


def test_it_is_checked_as_it_is_typed(form):
    page, _before = form
    page.click("label[for=before-dump]")
    page.fill("#dump-database", "shop")
    page.click("#add-before button")
    page.fill("#dump-database-2", "shop")
    page.wait_for_selector("#form-errors:has-text('before_backup number 2 would write over the "
                           "dump of number 1, shop.dump')")
    page.fill("#dump-to-2", "dumps/")
    page.wait_for_selector("#form-errors", state="detached")
