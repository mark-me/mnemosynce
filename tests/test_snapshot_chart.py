"""The chart of a task's snapshots on the Snapshots page (#192)."""

import re
from datetime import date, timedelta

import pytest
import yaml

from backup_server.database import LogDB
from backup_server.retention import retention
from tests.helpers import make_task_status
from web.dashboard_data import format_bytes
from web.snapshot_chart import CUT_WIDTH, chart

TODAY = date(2026, 12, 23)  # a Wednesday
# Newest first: daily; daily and weekly; weekly; monthly and weekly; yearly and monthly
NAMES = ["2026-12-23", "2026-12-21", "2026-12-14", "2026-12-01", "2026-11-02"]
RULES = ["daily", "weekly", "weekly", "monthly", "yearly"]


def _space(added, full_copy=9_000, freed=10):
    return {"added": added, "full_copy": full_copy, "freed": freed}


def _chart(*added, names=NAMES, today=TODAY):
    spaces = {n: _space(a) for n, a in zip(names, added, strict=True)}
    return chart(names, spaces, retention(names, today=today))


# --- the bars and the totals --------------------------------------------------------


def test_a_bar_per_snapshot_in_the_colour_of_its_heaviest_rule():
    found = _chart(100, 200, 300, 400, 800)
    assert [b["name"] for b in found["bars"]] == NAMES
    assert [b["rule"] for b in found["bars"]] == RULES
    assert [b["added"] for b in found["bars"]] == ["100 B", "200 B", "300 B", "400 B", "800 B"]


def test_the_totals_per_rule_add_up_to_what_all_snapshots_added():
    found = _chart(100, 200, 300, 400, 800)
    assert [(t["label"], t["added"]) for t in found["totals"]] == [
        ("Daily", "100 B"), ("Weekly", "500 B"), ("Monthly", "400 B"), ("Yearly", "800 B")]


def test_a_snapshot_no_rule_keeps_has_a_group_of_its_own():
    names = ["2026-12-23", "2026-12-15", "2026-12-14", "2026-12-01"]
    found = _chart(1, 2, 3, 4, names=names)
    assert found["bars"][1]["rule"] == "none"
    assert found["totals"][-1] == {"rule": "none", "label": "Goes at the next backup",
                                   "added": "2 B"}
    assert "Goes at the next backup" in found["bars"][1]["details"]


def test_the_details_hold_every_figure():
    assert _chart(100, 200, 300, 400, 800)["bars"][0]["details"].splitlines() == [
        "2026-12-23: 100 B added", "As a full copy: 9.0 kB", "Freed when deleted: 10 B",
        "Kept until 2026-12-29"]


# --- the oldest snapshot ------------------------------------------------------------


def test_the_oldest_is_not_cut_off_at_three_times_the_next():
    found = _chart(100, 200, 300, 400, 1200)
    assert not found["cut"] and not any(b["cut"] for b in found["bars"])
    assert [b["width"] for b in found["bars"]] == [8.33, 16.67, 25, 33.33, 100]


def test_the_oldest_is_cut_off_above_three_times_the_next():
    found = _chart(100, 200, 300, 400, 1201)
    assert found["cut"] and [b["cut"] for b in found["bars"]] == [False] * 4 + [True]
    # The others keep their proportions, and the oldest stays the longest
    assert [b["width"] for b in found["bars"]] == [18.75, 37.5, 56.25, CUT_WIDTH, 100]
    assert found["bars"][-1]["added"] == "1.2 kB"


def test_only_the_oldest_is_ever_cut_off():
    found = _chart(100, 90_000, 300, 400, 800)
    assert not found["cut"] and found["bars"][1]["width"] == 100


@pytest.mark.parametrize("added", [(5,), (0,)])
def test_one_snapshot(added):
    found = _chart(*added, names=["2026-12-23"])
    assert not found["cut"] and len(found["bars"]) == 1


def test_nothing_added_since_the_oldest():
    found = _chart(0, 0, 0, 0, 800)
    assert not found["cut"] and [b["width"] for b in found["bars"]] == [0, 0, 0, 0, 100]


# --- what is not counted ------------------------------------------------------------


def test_a_snapshot_not_counted_has_no_bar_and_is_in_no_total():
    spaces = {n: _space(100) for n in NAMES[1:]}
    spaces[NAMES[1]]["added"] = None
    spaces["2026-10-01"] = _space(5_000)  # counted, and deleted since
    found = chart(NAMES, spaces, retention(NAMES, today=TODAY))
    assert [b["added"] for b in found["bars"]] == ["", "", "100 B", "100 B", "100 B"]
    assert [b["details"] == "" for b in found["bars"]] == [True, True, False, False, False]
    assert [t["added"] for t in found["totals"]] == ["100 B"] * 3


def test_no_chart_before_the_first_count():
    assert chart(NAMES, {}, retention(NAMES, today=TODAY)) is None
    assert chart([], {}, {}) is None


# --- on the page --------------------------------------------------------------------


@pytest.fixture
def task(app, tmp_path):
    """The task photos with three snapshots, not counted yet."""
    names = [(date.today() - timedelta(days=d)).isoformat() for d in (0, 1, 2)]
    for name in names:
        (tmp_path / "store" / "photos" / name).mkdir(parents=True)
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(tmp_path / "store"), "dir_backup_remote": "/r",
        "tasks": [{"name": "photos", "dir_source": "/s"}]}))
    return names


def test_the_page_shows_the_chart_and_the_same_figures_as_the_list(app, client, task):
    status = make_task_status(name="photos")
    status["space"] = {
        "dt_counted": 1.0, "used": 1, "full_copies": 1, "store_size": 1, "store_free": 1,
        "snapshots": [{"name": n, "added": a, "freed": 1, "full_copy": 5}
                      for n, a in zip(task[1:], (20_000, 900_000), strict=True)]}
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.add_task_run(status)
    html = client.get("/snapshots/photos/").get_data(as_text=True)
    drawn = html.split('id="snapshot-chart"')[1].split('id="snapshot-list"')[0]
    listed = html.split('id="snapshot-list"')[1]
    for size in (20_000, 900_000):
        assert format_bytes(size) in drawn and format_bytes(size) in listed
    assert len(re.findall(r'class="chart-row"', drawn)) == 3
    assert drawn.count('tabindex="0"') == 2 and "Not counted yet" in drawn
    assert "its bar is cut off" in drawn and drawn.count("chart-bar-cut") == 1
    assert "js/snapshot_chart.js" in html
    # Closed until it is opened, with the totals in the line that shows
    assert re.search(r'<details [^>]*id="snapshot-chart">', html)
    assert re.search(r"Daily|Weekly|Monthly|Yearly", drawn.split("</summary>")[0])


def test_the_page_has_no_chart_before_the_first_count(client, task):
    html = client.get("/snapshots/photos/").get_data(as_text=True)
    assert 'id="snapshot-list"' in html
    assert "snapshot-chart" not in html and "snapshot_chart.js" not in html
