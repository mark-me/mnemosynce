"""The Activity page: what runs now, and below it what ran."""

import re

import pytest

from backup_server.database import LogDB
from tests.test_accessibility import chromium, demo, page  # noqa: F401
from tests.test_dashboard_now import _run
from web.run_state import state


@pytest.fixture
def db(app):
    with LogDB(str(app.config["DB_PATH"])) as db:
        for hours in range(1, 28):
            _run(db, "t0", hours)
        _run(db, "t1", 30)
        yield db


def _part(html: str, start: str) -> str:
    """The opening tag of the element with this id."""
    return re.search(rf'<[^>]*id="{start}"[^>]*>', html, re.S)[0]


@pytest.mark.parametrize("old, new", [
    ("/progress/", "/activity/"),
    ("/dashboard/history", "/activity/"),
    ("/dashboard/history?page=2", "/activity/?page=2"),
    ("/dashboard/history/t1", "/activity/?task=t1"),
    ("/dashboard/history/t0?page=2", "/activity/?task=t0&page=2"),
    ("/dashboard/history/a%20b%26c", "/activity/?task=a+b%26c"),
])
def test_the_old_addresses_lead_to_the_page(client, old, new):
    assert client.get(old).location == new


def test_without_a_run_it_says_so_in_one_line(client, monkeypatch):
    monkeypatch.setattr("web.routes.activity.state", type(state)())
    html = client.get("/activity/").get_data(as_text=True)
    assert "Nothing is running." in html and "hidden" not in _part(html, "idle-text")
    for closed in ("run-details", "status-badge", "log"):
        assert "hidden" in _part(html, closed), closed
    assert 'id="run-btn"' in html


def test_a_run_shows_above_the_history_whatever_the_history_is_of(client, db):
    state.start(task_name="t1", tasks=["t1"])
    try:
        html = client.get("/activity/?task=t0&page=2").get_data(as_text=True)
        assert "hidden" not in _part(html, "run-details")
        assert "hidden" in _part(html, "idle-text")
        assert html.index('id="run-details"') < html.index('id="history"')
        # The log is there, and folded
        assert "hidden" not in _part(html, "log") and " open" not in _part(html, "log")
    finally:
        state.finish(success=True)


def test_the_choice_of_a_task_and_the_page_are_about_the_history(client, db):
    first = client.get("/activity/?task=t0").get_data(as_text=True)
    assert first.count('class="accordion-item"') == 25
    assert "/activity/?task=t0&amp;page=2#history" in first
    second = client.get("/activity/?task=t0&page=2").get_data(as_text=True)
    assert second.count('class="accordion-item"') == 2
    assert 'data-url="/activity/history?task=t0&amp;page=2"' in second


def test_the_history_alone_is_that_of_the_page(client, db):
    alone = client.get("/activity/history?task=t1").get_data(as_text=True)
    assert "<html" not in alone and alone.count('class="accordion-item"') == 1
    assert alone.strip() in client.get("/activity/?task=t1").get_data(as_text=True)


def test_a_run_keeps_its_name_when_a_newer_one_comes(client, db):
    def names():
        return re.findall(r'<div id="(run-backup-\d+)"', client.get(
            "/activity/history?task=t1").get_data(as_text=True))
    before = names()
    _run(db, "t1", 0.1)
    assert names()[1:] == before and len(set(names())) == 2


@pytest.mark.accessibility
def test_a_run_that_ends_goes_into_the_history(page, demo):  # noqa: F811
    """Without a reload: what was open stays open, and the keyboard stays where it was."""
    demo.state("activity")
    try:
        page.goto(demo.base + "/activity/")
        page.wait_for_selector("#progress-card:visible")
        page.locator("#history-list .accordion-button").first.click()
        name = page.evaluate("() => document.activeElement.getAttribute('aria-controls')")
        page.evaluate("""() => {
          window.same = true;
          document.querySelector('#history-list .accordion').dataset.old = '1';
        }""")
        demo.state("")                                # the run is over
        page.clock.run_for(20_000)
        page.wait_for_selector("#history-list .accordion:not([data-old])")
        assert page.evaluate("() => window.same")
        assert page.evaluate(
            "() => document.activeElement.getAttribute('aria-controls')") == name
        assert page.locator(f"#{name}.show").count() == 1
        assert page.locator("#run-details").is_visible()
        # And one that starts by its schedule shows by itself
        demo.state("activity")
        page.clock.run_for(20_000)
        page.wait_for_selector("#idle-text", state="hidden")
        page.wait_for_selector("#run-btn:disabled")
        # The log is folded until it is asked for
        assert not page.locator("#log-output").is_visible()
        page.locator("#log summary").click()
        assert page.locator("#log-output").is_visible()
    finally:
        demo.state("")
