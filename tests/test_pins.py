"""Pinned snapshots (#335): kept whatever the retention says, until they are unpinned.

Covers:

- The file with the pins: what it holds, what is refused, and a snapshot removed by hand.
- Whole runs with the real scripts: a pinned snapshot stays in both stores with the smallest
  policy and goes once unpinned; no backup on the day of a pinned one; a file that cannot be
  read; a new local store that leaves the pins on the remote store.
- What the history, the progress and the report say on such a day.
- The pages: the pin page, the badge, the chart, and a task that is running.
"""

import html
import json
import re
import shutil
from datetime import date

import pytest
import yaml

from backup_server import pins
from backup_server.backup_task import hold_task_lock
from backup_server.database import LogDB
from backup_server.email_report import describe_failures, describe_pinned, run_failed
from tests.email_samples import parts
from tests.test_accessibility import (  # noqa: F401 (fixtures)
    PHONE,
    STILL,
    _axe,
    _tab_to,
    chromium,
    demo,
    page,
)
from tests.test_retention_policy import _names, pages, server  # noqa: F401 (fixtures)
from web import snapshot_browser
from web.dashboard_data import get_step_estimates, get_task_history
from web.keeping_less import removed

ONLY_TODAY = {"daily": 1, "weekly": 0, "monthly": 0, "yearly": 0}


def _today(back: int = 0) -> str:
    return _names(date.today(), back)[0]


# --- the file -----------------------------------------------------------------------


def test_the_pins_are_kept_with_their_notes(tmp_path):
    assert pins.read(tmp_path) == {}
    pins.write(tmp_path, {"2026-12-16": "vóór de upgrade", "2026-01-02": ""})
    assert pins.read(tmp_path) == {"2026-01-02": "", "2026-12-16": "vóór de upgrade"}
    assert [p.name for p in tmp_path.iterdir()] == [pins.FILE]
    pins.write(tmp_path, {})
    assert (tmp_path / pins.FILE).read_text() == "{}\n"      # the remote store must hear it


@pytest.mark.parametrize("text", [
    "", "no json", "[]", '{"2026-12-16": 3}', '{"../x": ""}', '{"2026-13-40": ""}', "[" * 99_999])
def test_a_file_that_cannot_be_read_is_told(tmp_path, text):
    (tmp_path / pins.FILE).write_text(text)
    with pytest.raises(pins.PinsError, match="cannot be read"):
        pins.read(tmp_path)


def test_a_note_is_one_line_and_not_too_long():
    assert pins.note_of("  before\r\n the\tupgrade ") == "before the upgrade"
    assert len(pins.note_of("x" * 5000)) == pins.LONGEST_NOTE


def test_the_pin_of_a_snapshot_that_was_removed_goes_with_it(tmp_path):
    (tmp_path / "2026-12-16").mkdir()
    pins.write(tmp_path, {"2026-12-16": "", "2026-12-15": "gone"})
    pins.forget_removed(tmp_path)
    assert pins.read(tmp_path) == {"2026-12-16": ""}
    pins.forget_removed(tmp_path / "not there")


# --- whole runs ---------------------------------------------------------------------


def _pin(server, *names: str, task: str = "docs") -> None:  # noqa: F811
    pins.write(server.root / "local" / task, dict.fromkeys(names, "a note"))


def _last(server, task: str = "docs") -> dict:  # noqa: F811
    return get_task_history(server.root / "log.db", task)[0]


def test_a_pinned_snapshot_stays_in_both_stores_until_it_is_unpinned(server):  # noqa: F811
    server()                                              # all five are on the remote store
    _pin(server, _today(3))
    two = [_today(3), _today()]
    found = server(retention=ONLY_TODAY)
    assert found["docs"] == (two, two) and found["photos"] == ([_today()], [_today()])
    sent = server.root / "remote" / "docs" / pins.FILE
    assert json.loads(sent.read_text()) == {_today(3): "a note"}
    _pin(server)
    assert server(retention=ONLY_TODAY)["docs"] == ([_today()], [_today()])
    assert json.loads(sent.read_text()) == {}


def test_no_backup_on_the_day_of_a_pinned_snapshot(server):  # noqa: F811
    marker = server.root / "ran"
    server.config["tasks"][0]["before_backup"] = f"touch {marker}"
    # The source need not be there either, such as a laptop that is off
    shutil.rmtree(server.root / "source")
    _pin(server, _today())
    found = server(retention=ONLY_TODAY)
    assert found["docs"] == ([_today()], [_today()])       # the steps after it went on
    assert (server.root / "local" / "docs" / _today() / "a").read_text() == "one"
    assert not marker.exists()
    run = _last(server)
    assert run["success"] and [s["success"] for s in run["steps"]] == [True] * 4
    backup = run["steps"][0]
    assert backup["pinned"] and backup["skip_reason"] == pins.PINNED_TODAY
    assert not _last(server, "photos")["success"]          # its source is gone
    # A backup that did not run says nothing about how long one takes
    (server.root / "source").mkdir()
    before = get_step_estimates(server.root / "log.db")["docs"]
    server()
    assert get_step_estimates(server.root / "log.db")["docs"] == before > 0


def test_once_unpinned_the_next_backup_of_that_day_replaces_it(server):  # noqa: F811
    source = server.root / "source" / "a"
    snapshot = server.root / "local" / "docs" / _today() / "a"
    _pin(server, _today())
    source.write_text("two!")
    server()
    assert snapshot.read_text() == "one"
    _pin(server)
    server()
    assert snapshot.read_text() == "two!"


def test_a_new_snapshot_of_a_day_is_not_pinned_by_the_one_that_was_removed(server):  # noqa: F811
    _pin(server, _today())
    shutil.rmtree(server.root / "local" / "docs" / _today())
    server()
    assert not _last(server)["steps"][0]["pinned"]
    assert pins.read(server.root / "local" / "docs") == {}


@pytest.mark.parametrize("today", [True, False])
def test_a_file_that_cannot_be_read_removes_nothing(server, today):  # noqa: F811
    folder = server.root / "local" / "docs"
    if not today:
        shutil.rmtree(folder / _today())
    server.root.joinpath("source", "a").write_text("two!")
    (folder / pins.FILE).write_text("{")
    found = server(retention=ONLY_TODAY)
    assert found["docs"][0] == sorted(_names(date.today(), 0, 1, 2, 3, 4))
    # Of today there may be a pin, so it is not replaced; without one the backup is made
    assert (folder / _today() / "a").read_text() == ("one" if today else "two!")
    run = _last(server)
    failed = run["steps"][0 if today else 1]
    assert not run["success"] and "which snapshots are pinned cannot be read" \
        in failed["skip_reason"]


def test_a_new_local_store_leaves_the_pins_on_the_remote_store(server):  # noqa: F811
    server()
    _pin(server, _today(3), _today(4))
    server()
    shutil.rmtree(server.root / "local" / "docs")
    sent = server.root / "remote" / "docs" / pins.FILE
    both = {_today(3): "a note", _today(4): "a note"}
    server()
    assert json.loads(sent.read_text()) == both
    # Also when the new store pins one itself, and lets it go
    _pin(server, _today())
    server()
    assert json.loads(sent.read_text()) == both | {_today(): "a note"}
    _pin(server)
    assert server(retention=ONLY_TODAY)["docs"][1] == sorted(_names(date.today(), 0, 1, 2, 3, 4))
    assert json.loads(sent.read_text()) == both


def test_pins_on_the_remote_store_that_cannot_be_read_are_not_replaced(server):  # noqa: F811
    server()
    sent = server.root / "remote" / "docs" / pins.FILE
    sent.write_text("{")
    _pin(server, _today(3))
    server()
    assert sent.read_text() == "{" and not _last(server)["success"]


# --- what is said about it ----------------------------------------------------------


def test_the_report_names_the_task_and_is_no_failure(tmp_path):
    from tests.email_samples import GOOD, _report, _status

    pinned = _status("docs", GOOD)
    pinned["steps"][0] |= {"skip_reason": pins.PINNED_TODAY, "skipped": True}
    statuses = [pinned, _status("photos", GOOD)]
    assert describe_pinned(statuses) == ["docs"]
    assert describe_failures(statuses) == [] and not run_failed(statuses, [])
    mail = _report(LogDB(tmp_path / "log.db"), statuses)
    assert "FAILED" not in mail["Subject"].upper()
    for part in parts(mail):
        assert "pinned" in part and "docs" in part.split("pinned", 1)[1]


# --- the pages ----------------------------------------------------------------------


def _text(response) -> str:
    return re.sub(r"\s+", " ", html.unescape(response.get_data(as_text=True)))


@pytest.fixture
def folder(app, pages):  # noqa: F811
    """The task docs, with snapshots of today and the two days before."""
    pages(retention=ONLY_TODAY)
    return app.config["DATA_ROOT"] / "store" / "docs"


def test_pinning_and_unpinning_on_the_page(client, folder):
    url = f"/snapshots/docs/{_today(1)}"
    shown = _text(client.get(f"{url}/pin"))
    assert "stays in both stores until you unpin it" in shown and "Unpin" not in shown
    assert "snapshot of today" not in shown
    listed = client.post(f"{url}/pin", data={"note": " before <b>\nthe upgrade "},
                         follow_redirects=True)
    assert f"Snapshot {_today(1)} is pinned." in _text(listed)
    assert pins.read(folder) == {_today(1): "before <b> the upgrade"}
    row = _text(listed).split(f">{_today(1)}</a>")[1].split("</tr>")[0]
    assert "Pinned" in row and "Goes at the next backup" not in row
    assert "Unpin, or change the note" in row
    assert "before &lt;b&gt; the upgrade" in listed.get_data(as_text=True)
    shown = _text(client.get(f"{url}/pin"))
    assert 'value="before <b> the upgrade"' in shown
    assert "once unpinned, the next backup removes it from both stores" in shown
    client.post(f"{url}/unpin")
    assert pins.read(folder) == {}


def test_the_pin_page_of_today_says_what_it_means(client, folder):
    url = f"/snapshots/docs/{_today()}"
    assert "the task makes no other backup today" in _text(client.get(f"{url}/pin"))
    client.post(f"{url}/pin", data={"note": ""})
    shown = _text(client.get(f"{url}/pin"))
    assert "The retention then keeps it until" in shown
    assert "The next backup of today replaces it." in shown


def test_the_chart_and_the_space_page_show_the_pin(client, folder):
    pins.write(folder, {_today(2): ""})
    listed = _text(client.get("/snapshots/docs/"))
    assert "chart-bar rule-pinned" in listed and "Pinned: kept until you unpin it" in listed
    space = _text(client.get("/dashboard/space/docs"))
    assert space.count("badge rule-pinned") == 1 and "until you unpin it" in space


def test_nothing_changes_while_the_task_runs(client, folder):
    pins.write(folder, {_today(2): "x"})
    for name, action in ((_today(1), "pin"), (_today(2), "unpin")):
        with hold_task_lock(folder):
            answer = client.post(f"/snapshots/docs/{name}/{action}", follow_redirects=True)
        assert "of this task is running; try again" in _text(answer)
    assert pins.read(folder) == {_today(2): "x"}


@pytest.mark.parametrize("name", ["2020-01-01", "..", "pins.json"])
def test_only_a_snapshot_that_is_there(client, folder, name):
    assert client.post(f"/snapshots/docs/{name}/pin").status_code in (404, 405, 308)
    assert client.get(f"/snapshots/other/{_today()}/pin").status_code == 404
    assert not (folder / pins.FILE).exists()


def test_a_file_that_cannot_be_read_is_on_the_page_and_stays(client, folder):
    (folder / pins.FILE).write_text("{")
    listed = client.post(f"/snapshots/docs/{_today()}/pin", follow_redirects=True)
    assert "which snapshots are pinned cannot be read" in _text(listed)
    assert f"/{_today()}/pin" not in _text(listed) and (folder / pins.FILE).read_text() == "{"
    assert client.get("/dashboard/space/docs").status_code == 200


def test_the_question_before_keeping_less_leaves_out_a_pinned_one(folder):
    now = {"dir_backup_local": str(folder.parent), "tasks": [{"name": "docs"}]}
    then = {**now, "retention": ONLY_TODAY}
    assert removed(now, then) == [{"task": "docs", "snapshots": _names(date.today(), 2, 1)}]
    pins.write(folder, {_today(1): ""})
    assert removed(now, yaml.safe_load(yaml.dump(then))) \
        == [{"task": "docs", "snapshots": [_today(2)]}]


# --- in a browser -------------------------------------------------------------------


@pytest.mark.accessibility
def test_pinning_with_the_keyboard_on_a_phone(page, demo):  # noqa: F811
    page.set_viewport_size(PHONE)
    page.goto(demo.base + "/snapshots/documents/")
    page.add_style_tag(content=STILL)
    row = page.locator("tr:has(a[href$='/2027-03-14/pin'])")
    row.locator("[data-bs-toggle=dropdown]").focus()
    page.keyboard.press("Enter")
    item = row.locator("a[href$='/pin']")
    item.wait_for(state="visible")
    for _ in range(8):
        if item.evaluate("e => e === document.activeElement"):
            break
        page.keyboard.press("ArrowDown")
    with page.expect_navigation():
        page.keyboard.press("Enter")
    page.add_style_tag(content=STILL)
    _tab_to(page, "#note")
    # A screen reader hears what it means with the form, before anything happens
    form = page.locator("form:has(#note)")
    assert "until you unpin it" in page.locator(
        "#" + form.get_attribute("aria-describedby")).inner_text()
    page.keyboard.type("before the upgrade")
    with page.expect_navigation():
        page.keyboard.press("Enter")
    page.add_style_tag(content=STILL)
    assert "before the upgrade" in row.inner_text() and "Pinned" in row.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert _axe(page) == []
    page.goto(demo.base + "/snapshots/documents/2027-03-14/pin")
    page.add_style_tag(content=STILL)
    assert _axe(page) == []
    _tab_to(page, "form[action$='/unpin'] button")
    with page.expect_navigation():
        page.keyboard.press("Enter")
    assert "Pinned" not in row.inner_text()


def test_the_pins_for_a_page_are_of_a_folder_in_the_store(tmp_path):
    """The name of the task comes from the address of the space page."""
    store = tmp_path / "store"
    (store / "photos").mkdir(parents=True)
    pins.write(store / "photos", {"2026-12-18": "mine"})
    pins.write(tmp_path, {"2026-12-18": "outside"})
    config = {"dir_backup_local": str(store)}
    assert snapshot_browser.pins_of(config, "photos") == {"2026-12-18": "mine"}
    for name in ("..", ".", "gone", "photos/.."):
        assert snapshot_browser.pins_of(config, name) == {}
    assert snapshot_browser.pins_of({"dir_backup_local": str(tmp_path / "gone")}, "photos") == {}
