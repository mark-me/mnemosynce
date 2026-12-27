"""The retention policy of the configuration (#336).

Covers:

- Without ``retention`` the same snapshots stay as before v1.9.0, on every day of several years.
- The script that removes and the module with the rules agree, whatever the policy.
- The policy of a task: number by number its own, that for all tasks, the default.
- What is refused, in the editor and when a backup starts.
- A clock that is far ahead, with a policy that leaves few snapshots.
- Whole runs, with the real scripts: what goes, here and on the remote store.
- The pages: the rules, the dates and the legend by the policy of the task.
"""

import os
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

import backup_server.main as main_module
from backup_server.config_file import ConfigFile, SettingsError, retention_errors, task_errors
from backup_server.database import LogDB
from backup_server.retention import (
    KEPT_LIST,
    Policy,
    doubtful_dates,
    kept_by,
    last_left,
    policy_of,
    remember,
    retention,
)
from tests.helpers import make_task_status
from web.config_save import config_errors
from web.dashboard_data import get_task_history

SCRIPT = Path(__file__).parent.parent / "src" / "backup_server" / "delete_old_backups.sh"
DAY = timedelta(days=1)


def _names(today: date, *days_back: int) -> list[str]:
    return [(today - timedelta(days=d)).isoformat() for d in days_back]


def _left(names: list[str], policy: Policy, today: date) -> list[str]:
    return sorted(n for n, rules in kept_by(names, policy, today).items() if rules)


# --- the defaults are what was kept before ------------------------------------------


def _kept_before(names: list[str], today: date) -> list[str]:
    """What v1.8.0 kept: its script, line by line."""
    names = sorted(names)

    def first(found) -> set[str]:
        return set(list(found)[:1])

    kept = {n for n in names if n > today.isoformat()}
    for i in range(6):
        kept |= first(n for n in names if n.startswith(f"{today.year - i}-"))
    for i in range(13):
        month, year = today.month - i, today.year
        while month <= 0:
            month, year = month + 12, year - 1
        kept |= first(n for n in names if n.startswith(f"{year:04d}-{month:02d}-"))
    for i in range(5):
        monday = today - timedelta(days=today.weekday() + 7 * i)
        kept |= first(n for n in names
                      if monday.isoformat() <= n < (monday + 7 * DAY).isoformat())
    kept |= {(today - timedelta(days=i)).isoformat() for i in range(7)} & set(names)
    return sorted(kept)


@pytest.mark.parametrize("runs_on", [
    lambda day: True,
    lambda day: day.weekday() == 2,
    lambda day: day.day in (1, 15, 31),
    lambda day: day.toordinal() % 11 < 4,
], ids=["every day", "every Wednesday", "some days of the month", "with pauses"])
def test_without_a_policy_the_same_snapshots_stay_on_every_day(runs_on):
    left, day = [], date(2019, 12, 28)
    while day < date(2028, 3, 2):
        if runs_on(day):
            left.append(day.isoformat())
        before = _kept_before(left, day)
        assert _left(left, policy_of({}), day) == before, day
        left, day = before, day + DAY


# --- the rules ----------------------------------------------------------------------

POLICIES = {
    "the defaults": Policy(),
    "only today": Policy(1, 0, 0, 0),
    "no years": Policy(monthly=2, yearly=0),
    "only days": Policy(30, 0, 0, 0),
    "much": Policy(60, 30, 40, 20),
    "more than there are years": Policy(1, 0, 0, 10**12),
}


@pytest.mark.parametrize("policy", POLICIES.values(), ids=POLICIES.keys())
def test_the_script_removes_what_no_rule_keeps(tmp_path, policy):
    if not shutil.which("bash") or not shutil.which("python3"):
        pytest.skip("the retention script needs bash and python3")
    today = date.today()
    names = _names(today, -400, *range(0, 45), 61, 75, 100, 200, 370, 400, 800, 2500, 6000)
    for name in names:
        (tmp_path / "t" / name).mkdir(parents=True)
    subprocess.run(["bash", str(SCRIPT), "t", str(tmp_path), str(tmp_path / "log"),
                    *policy.as_args()], check=True, capture_output=True)
    left = sorted(p.name for p in (tmp_path / "t").iterdir() if p.is_dir())
    assert left == _left(names, policy, today)
    assert today.isoformat() in left


@pytest.mark.parametrize("numbers", [["7"], ["7", "5", "13"], ["7", "5", "x", "6"]])
def test_the_script_removes_nothing_when_its_numbers_are_wrong(tmp_path, numbers):
    names = _names(date.today(), 0, 2000, 4000)
    for name in names:
        (tmp_path / "t" / name).mkdir(parents=True)
    done = subprocess.run(["bash", str(SCRIPT), "t", str(tmp_path), str(tmp_path / "log"),
                           *numbers], capture_output=True)
    assert done.returncode != 0
    assert sorted(p.name for p in (tmp_path / "t").iterdir() if p.is_dir()) == sorted(names)


@pytest.mark.parametrize("policy", POLICIES.values(), ids=POLICIES.keys())
def test_a_snapshot_stays_through_its_date(policy):
    """Day by day: the date a page shows is the last day the snapshot is there."""
    start = date(2026, 12, 16)
    left = _left(_names(start, *range(0, 45), 60, 100, 200, 340, 400, 800, 1500), policy, start)
    until = {n: r["until"] for n, r in retention(left, policy, start).items()}
    for days in range(800):
        day = start + timedelta(days=days)
        assert _left(left, policy, day) == [n for n in left if day.isoformat() <= until[n]], day
        left = _left(left, policy, day)


def test_a_date_past_the_calendar_is_its_last_day():
    huge = Policy(10**12, 10**12, 10**12, 10**12)
    for rule in ("daily", "weekly", "monthly", "yearly"):
        only = Policy(**{"daily": 1, "weekly": 0, "monthly": 0, "yearly": 0, rule: 10**12})
        assert retention(["2026-01-01"], only, date(2026, 1, 1))["2026-01-01"]["until"] \
            == "9999-12-31"
    assert _left(["2020-01-01"], huge, date(2026, 1, 1)) == ["2020-01-01"]


# --- the policy of a task -----------------------------------------------------------


def test_a_task_takes_what_it_does_not_set_from_the_policy_for_all():
    config = {"retention": {"monthly": 24, "yearly": 0}}
    assert policy_of({}) == policy_of({}, {"name": "a"}) == Policy(7, 5, 13, 6)
    assert policy_of(config) == policy_of(config, {"name": "a"}) == Policy(7, 5, 24, 0)
    assert policy_of(config, {"retention": {"yearly": 10, "daily": 2}}) == Policy(2, 5, 24, 10)
    assert policy_of(config, {"retention": {}}) == Policy(7, 5, 24, 0)


@pytest.mark.parametrize("wrong", [None, 5, [7], {"daily": 0}, {"daily": "7"}, {"yearly": -1},
                                   {"weekly": True}, {"hourly": 3}])
def test_a_page_goes_by_the_rest_when_a_number_cannot_be_used(wrong):
    config = {"retention": {"daily": 3}}
    assert policy_of(config, {"retention": wrong}) == Policy(daily=3)
    assert policy_of({"retention": wrong}) == Policy()


# --- what is refused ----------------------------------------------------------------

WRONG = [
    (None, "retention must have numbers of its own"),
    (7, "retention must have numbers of its own"),
    ({"daily": 0}, "daily must be a whole number of 1 or more, not '0'"),
    ({"weekly": -1}, "weekly must be a whole number of 0 or more, not '-1'"),
    ({"monthly": 1.5}, "monthly must be a whole number of 0 or more, not '1.5'"),
    ({"yearly": "6"}, "yearly must be a whole number of 0 or more, not '6'"),
    ({"yearly": True}, "yearly must be a whole number of 0 or more, not 'True'"),
    ({"hourly": 24}, "retention has no setting 'hourly'; it takes daily, weekly, monthly, yearly"),
]


def _config(tmp_path: Path, **settings) -> dict:
    (tmp_path / "source").mkdir(exist_ok=True)
    return {"dir_backup_local": str(tmp_path / "local"),
            "dir_backup_remote": str(tmp_path / "remote"),
            "email_sender": "", "email_report": "", "email_admin": "",
            "tasks": [{"name": "docs", "dir_source": str(tmp_path / "source")}], **settings}


@pytest.mark.parametrize("value, said", WRONG)
def test_a_wrong_policy_is_refused(tmp_path, value, said):
    config = _config(tmp_path, retention=value)
    assert said in retention_errors(config)[0]
    assert any(said in error for error in config_errors(yaml.dump(config)))
    path = tmp_path / "config.yml"
    path.write_text(yaml.dump(config))
    with pytest.raises(SettingsError, match="retention"):
        ConfigFile(str(path)).read()

    config = _config(tmp_path)
    config["tasks"][0]["retention"] = value
    said = f"Task 'docs': retention{said.removeprefix('retention')}" \
        if said.startswith("retention") else f"Task 'docs': retention: {said}"
    assert any(said in error for error in task_errors(config, config["tasks"][0]))
    assert any(said in error for error in config_errors(yaml.dump(config)))


def test_a_good_policy_is_not_refused(tmp_path):
    config = _config(tmp_path, retention={"daily": 1, "weekly": 0, "monthly": 0, "yearly": 0})
    config["tasks"][0]["retention"] = {}
    assert config_errors(yaml.dump(config)) == []


# --- a clock that is wrong ----------------------------------------------------------


@pytest.mark.parametrize("policy", POLICIES.values(), ids=POLICIES.keys())
def test_a_policy_with_few_snapshots_gives_no_false_alarm_and_a_wrong_clock_does(
        tmp_path, policy):
    """Ten years of a backup a week, and then one with the clock 9 years ahead."""
    def run(day: date) -> str | None:
        (tmp_path / day.isoformat()).mkdir()
        names = [p.name for p in tmp_path.iterdir()]
        if reason := doubtful_dates(names, last_left(tmp_path)):
            return reason
        for name in {n for n in names if n[0] == "2"} - set(_left(names, policy, day)):
            (tmp_path / name).rmdir()
        remember(tmp_path)
        return None

    day = date(2016, 1, 6)
    while day < date(2026, 1, 1):
        assert run(day) is None, day
        day += 7 * DAY
    there = {p.name for p in tmp_path.iterdir()}
    ahead = date(day.year + 9, 1, 1)
    assert ahead.isoformat() in run(ahead)
    # The clock is right again, and the snapshot with the wrong date is still there
    assert ahead.isoformat() in run(day)
    assert there < {p.name for p in tmp_path.iterdir()}
    (tmp_path / ahead.isoformat()).rmdir()
    assert run(day + DAY) is None


def test_a_gap_counts_until_a_retention_left_it(tmp_path):
    names = ["2024-01-01", "2026-01-01"]
    for name in names:
        (tmp_path / name).mkdir()
    assert last_left(tmp_path) == set()          # as after an update
    assert doubtful_dates(names, last_left(tmp_path))
    remember(tmp_path)
    assert (tmp_path / KEPT_LIST).read_text() == "2024-01-01\n2026-01-01\n"
    assert doubtful_dates(names, last_left(tmp_path)) is None
    assert doubtful_dates([*names, "2028-01-01"], last_left(tmp_path))
    (tmp_path / KEPT_LIST).write_bytes(b"\xff\xfe")   # not to be read
    assert last_left(tmp_path) == set()


# --- whole runs ---------------------------------------------------------------------


@pytest.fixture()
def server(tmp_path, monkeypatch):
    """Two tasks, each with the same old snapshots in both stores."""
    if not shutil.which("rsync"):
        pytest.skip("rsync is not installed")
    config = _config(tmp_path)
    (tmp_path / "source" / "a").write_text("one")
    (tmp_path / "remote").mkdir()
    config["tasks"].append({**config["tasks"][0], "name": "photos"})
    monkeypatch.setattr(main_module, "get_config", lambda: type("C", (), {
        "DB_PATH": str(tmp_path / "log.db"), "SSH_CONFIG_PATH": tmp_path / "none"})())
    monkeypatch.setattr(main_module, "_report", lambda *a: None)
    monkeypatch.chdir(tmp_path)

    def run(**settings) -> dict[str, tuple[list[str], list[str]]]:
        """A run; per task the snapshots there are in the local and in the remote store."""
        path = tmp_path / "config.yml"
        path.write_text(yaml.dump({**config, **settings}))
        main_module.main(str(path), mail_settings={})
        return {t["name"]: tuple(sorted(p.name for p in (tmp_path / store / t["name"]).iterdir()
                                        if p.is_dir()) for store in ("local", "remote"))
                for t in config["tasks"]}

    run.config, run.root = config, tmp_path
    today = date.today()
    run()
    for task in config["tasks"]:
        folder = tmp_path / "local" / task["name"]
        for name in _names(today, 1, 2, 3, 4):
            shutil.copytree(folder / today.isoformat(), folder / name)
    return run


def test_the_policy_decides_what_goes_here_and_on_the_remote_store(server):
    today = date.today()
    all_five = sorted(_names(today, 0, 1, 2, 3, 4))
    assert server() == {"docs": (all_five, all_five), "photos": (all_five, all_five)}

    only = {"weekly": 0, "monthly": 0, "yearly": 0}
    server.config["tasks"][1]["retention"] = {"daily": 2}
    three, two = sorted(_names(today, 0, 1, 2)), sorted(_names(today, 0, 1))
    assert server(retention={"daily": 3, **only}) == {"docs": (three, three),
                                                       "photos": (two, two)}
    # Keeping more brings nothing back
    del server.config["tasks"][1]["retention"]
    assert server()["photos"] == (two, two)
    kept = server.root / "local" / "photos" / KEPT_LIST
    assert kept.read_text().split() == two


def test_a_task_with_a_wrong_policy_is_refused_and_the_other_runs(server):
    server.config["tasks"][0]["retention"] = {"daily": 0}
    found = server(retention={"daily": 1, "weekly": 0, "monthly": 0, "yearly": 0})
    assert len(found["docs"][0]) == 5 and len(found["photos"][0]) == 1
    db = server.root / "log.db"
    assert not get_task_history(db, "docs")[0]["success"]
    assert get_task_history(db, "photos")[0]["success"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write everywhere")
def test_a_retention_that_cannot_be_remembered_is_still_a_success(server):
    (server.root / "local" / "docs" / f"{KEPT_LIST}.new").mkdir()
    server()
    assert get_task_history(server.root / "log.db", "docs")[0]["success"]


# --- the pages ----------------------------------------------------------------------


@pytest.fixture()
def pages(app, client):
    """The two pages with a task's snapshots, by the configuration given."""
    store = app.config["DATA_ROOT"] / "store"
    names = _names(date.today(), 0, 1, 2)
    for name in names:
        (store / "docs" / name).mkdir(parents=True)
    counted = {"used": 3, "full_copies": 3, "store_size": 9, "store_free": 5, "dt_counted": 1.0,
               "snapshots": [{"name": n, "added": 1, "freed": 1, "full_copy": 1} for n in names]}
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.add_task_run({**make_task_status("docs"), "space": counted})

    def get(task: dict | None = None, **settings) -> list[str]:
        app.config["CONFIG_PATH"].write_text(yaml.dump({
            "dir_backup_local": str(store),
            "tasks": [{"name": "docs", "dir_source": "/d", **(task or {})}], **settings}))
        return [client.get(url).get_data(as_text=True)
                for url in ("/snapshots/docs/", "/dashboard/space/docs")]

    return get


def test_the_pages_follow_the_policy_of_the_task(pages):
    today = date.today()
    for html in pages():
        for said in ("a snapshot of the last 7 days", "the first of each week, for 5 weeks",
                     "the first of each month, for 13 months",
                     "the first of each year, for 6 years"):
            assert said in html
    policy = {"retention": {"daily": 2, "weekly": 1, "yearly": 0}}
    for html in pages(policy, retention={"daily": 4, "monthly": 0}):
        legend = " ".join(html.split("data-kept-legend>")[1].split("</div>")[0].split())
        assert "a snapshot of the last 2 days ·" in legend
        assert "the first of each week, for 1 week." in legend
        assert "rule-monthly" not in legend and "rule-yearly" not in legend
        kept = retention(_names(today, 0, 1, 2), Policy(2, 1, 0, 0))
        assert f"until {kept[today.isoformat()]['until']}" in html
        gone = sum(1 for r in kept.values() if not r["rules"])
        assert html.count('kept">Goes at the next backup<') == gone


@pytest.mark.parametrize("wrong", [value for value, _ in WRONG])
def test_the_pages_show_with_a_policy_that_cannot_be_used(pages, wrong):
    for html in pages({"retention": wrong}, retention=wrong):
        assert "a snapshot of the last 7 days" in html
