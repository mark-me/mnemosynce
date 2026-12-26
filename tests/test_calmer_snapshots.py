"""The Snapshots page of a task (#279): one menu per snapshot, the search in one line and
the comparison folded, with everything that could be done before in its new place. The last
part does it in a browser, and runs with the accessibility tests.
"""

import re

import pytest
import yaml

from tests.test_accessibility import (  # noqa: F401 (fixtures)
    PHONE,
    _caught,
    _tab_to,
    chromium,
    demo,
    page,
)
from web import scheduler

NAMES = ["2026-03-01", "2026-03-02", "2026-03-03"]
BUSY = "a check can start when it has finished"


@pytest.fixture
def docs(app, tmp_path):
    """The task docs with three snapshots, of which the oldest was sent."""
    for name in NAMES:
        (tmp_path / "store" / "docs" / name).mkdir(parents=True)
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(tmp_path / "store"), "dir_backup_remote": "/r",
        "tasks": [{"name": "docs", "dir_source": "/s"}]}))


@pytest.fixture
def sent(monkeypatch):
    monkeypatch.setattr("web.routes.snapshots.checking.synced", lambda *args: {NAMES[0]})


def _menus(client) -> dict[str, str]:
    """The last cell of each snapshot in the list, by its name."""
    html = client.get("/snapshots/docs/").get_data(as_text=True)
    rows = html.split('id="snapshot-list"')[1].split("<tbody>")[1].split("</tbody>")[0]
    return {re.search(r"\d{4}-\d\d-\d\d", row)[0]: row.rsplit("<td", 1)[1]
            for row in rows.split("<tr>")[1:]}


def _choice(menu: str, against: str) -> str:
    return re.search(rf'<button type="submit" name="against" value="{against}".*?</button>',
                     menu, re.S)[0]


def test_each_snapshot_has_one_button_that_names_it(client, docs, sent):
    menus = _menus(client)
    assert list(menus) == NAMES[::-1]
    for name, menu in menus.items():
        assert menu.count('data-bs-toggle="dropdown"') == 1
        assert f'aria-label="Check or download {name}"' in menu
        assert f'action="/snapshots/docs/{name}/check"' in menu
        assert f'href="/snapshots/docs/{name}/download"' in menu
        # Nothing to click outside the menu but its button
        assert not re.search(r"<a |type=\"submit\"", menu.split("<ul")[0])


def test_a_snapshot_that_was_not_sent_says_so(client, docs, sent):
    menus = _menus(client)
    was, was_not = _choice(menus[NAMES[0]], "remote"), _choice(menus[NAMES[1]], "remote")
    assert "disabled" not in was and "not sent yet" not in was
    assert "disabled" in was_not and "not sent yet" in was_not
    assert all("disabled" not in _choice(menu, "source") for menu in menus.values())


def test_while_something_runs_the_checks_say_why_and_the_download_stays(client, docs, sent):
    assert not any(BUSY in menu for menu in _menus(client).values())
    assert scheduler.try_reserve_run()
    try:
        menus = _menus(client)
    finally:
        scheduler.release_run()
    for name, menu in menus.items():
        assert "disabled" in _choice(menu, "remote") and "disabled" in _choice(menu, "source")
        assert BUSY in menu.split(f'id="busy-{name}"')[1]
        assert f'aria-describedby="busy-{name}"' in menu.split("<ul")[0]
        assert "disabled" not in menu.split("/download")[1]


def test_the_comparison_is_folded_and_works_without_a_script(client, docs):
    html = client.get("/snapshots/docs/").get_data(as_text=True)
    folded = html.split('id="compare"')[1].split("</details>")[0]
    assert re.search(r'<details [^>]*folded" id="compare">', html)
    assert 'action="/snapshots/docs/compare"' in folded and 'type="submit"' in folded


# --- in a browser -------------------------------------------------------------------

LIST = "/snapshots/documents/"
FIRST = "#snapshot-list tbody tr:first-child"


@pytest.mark.accessibility
def test_the_menu_with_the_keyboard(page, demo):  # noqa: F811
    demo.state("snapshots")
    page.goto(demo.base + LIST)
    name = page.inner_text(f"{FIRST} a.font-monospace")
    _tab_to(page, f"[aria-label='Check or download {name}']")
    page.keyboard.press("Enter")
    page.wait_for_selector(f"{FIRST} .snapshot-menu.show")
    page.keyboard.press("Escape")
    page.wait_for_selector(f"{FIRST} .snapshot-menu", state="hidden")
    asked = _caught(page, f"{LIST}{name}/check")
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowDown")
    assert page.evaluate("() => document.activeElement.value") == "source"
    page.keyboard.press("Enter")
    page.wait_for_selector("h1:text('Caught')")
    assert len(asked) == 1 and "against=source" in asked[0]
    page.unroute_all()


@pytest.mark.accessibility
def test_the_menu_downloads_the_snapshot(page, demo):  # noqa: F811
    page.goto(demo.base + LIST)
    name = page.inner_text(f"{FIRST} a.font-monospace")
    page.click(f"{FIRST} [data-bs-toggle]")
    with page.expect_download() as download:
        page.click(f"{FIRST} >> text=Download as a zip")
    assert download.value.suggested_filename == f"documents-{name}.zip"


@pytest.mark.accessibility
def test_a_link_opens_the_comparison(page, demo):  # noqa: F811
    page.goto(demo.base + "/snapshots/")
    page.goto(demo.base + LIST)
    assert not page.is_visible("#old")
    page.evaluate("() => { location.hash = '#compare'; }")
    page.wait_for_selector("#old")
    page.goto(demo.base + "/snapshots/")
    page.goto(demo.base + LIST + "#compare")
    page.wait_for_selector("#old")
    page.click("#compare button")
    page.wait_for_selector("#compare-result:not([hidden])")


@pytest.mark.accessibility
@pytest.mark.parametrize("size", [None, PHONE], ids=["computer", "phone"])
def test_the_first_snapshots_and_their_menus_show_without_scrolling(page, demo, size):  # noqa: F811
    usual = page.viewport_size
    try:
        if size:
            page.set_viewport_size(size)
        page.goto(demo.base + LIST)
        for n in (1, 2, 3):
            box = page.locator(f"#snapshot-list tbody tr:nth-child({n}) [data-bs-toggle]"
                               ).bounding_box()
            assert box["y"] + box["height"] <= page.viewport_size["height"]
            assert box["x"] + box["width"] <= page.viewport_size["width"]
        # Nor is a menu cut off by a table with a single line, or covered by the next lines
        for rows in ("many", "one"):
            if rows == "one":
                page.reload()
                page.evaluate("() => document.querySelectorAll('#snapshot-list tbody "
                              "tr:not(:first-child)').forEach(row => row.remove())")
            page.click(f"{FIRST} [data-bs-toggle]")
            page.wait_for_selector(f"{FIRST} .snapshot-menu.show")
            covered = page.evaluate("""() => [...document.querySelectorAll(
                '.snapshot-menu.show .dropdown-item')].filter(item => {
                  const at = item.getBoundingClientRect();
                  return [at.left + 5, at.right - 5].some(x =>
                    !item.closest('ul').contains(
                      document.elementFromPoint(x, at.top + at.height / 2)));
                }).map(item => item.textContent.trim())""")
            assert covered == [], rows
    finally:
        page.set_viewport_size(usual)
