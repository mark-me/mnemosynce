"""Where the space goes, on the local store (#58)."""

import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from backup_server.backup_task import BackupTask
from backup_server.database import INTERRUPTED_STEP, LogDB
from backup_server.email_report import run_failed
from backup_server.space import count_task, doubtful_dates, kept_by, retention
from tests.helpers import make_step, make_task_status
from web.dashboard_data import format_bytes

RETENTION_SCRIPT = Path(__file__).parent.parent / "src" / "backup_server" / "delete_old_backups.sh"


def _file(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(os.urandom(size))
    return path


def _snapshots(task_dir: Path) -> None:
    """Three snapshots as backup.sh makes them: an unchanged file is a hard
    link to the snapshot before (rsync's --link-dest)."""
    first, second, third = (task_dir / d for d in ("2026-12-14", "2026-12-15", "2026-12-16"))
    _file(first / "photos" / "a.jpg", 300_000)
    _file(first / "notes.txt", 20_000)            # changed in the second
    second.mkdir()
    (second / "photos").mkdir()
    os.link(first / "photos" / "a.jpg", second / "photos" / "a.jpg")
    _file(second / "notes.txt", 25_000)
    _file(second / "draft.txt", 40_000)           # deleted before the third
    third.mkdir()
    (third / "photos").mkdir()
    os.link(first / "photos" / "a.jpg", third / "photos" / "a.jpg")
    os.link(second / "notes.txt", third / "notes.txt")
    _file(third / "photos" / "b.jpg", 500_000)
    _file(task_dir / "backup.log", 5_000)         # not a snapshot


def _du(*paths: Path, links: bool = False) -> list[int]:
    if not shutil.which("du"):
        pytest.skip("du is not installed")
    cmd = ["du", "-s", "--block-size=1", *(["-l"] if links else []), *map(str, paths)]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return [int(line.split()[0]) for line in out.splitlines()]


# --- counting -----------------------------------------------------------------------


def test_the_space_matches_du(tmp_path):
    _snapshots(tmp_path)
    space = count_task(tmp_path)
    names = ["2026-12-14", "2026-12-15", "2026-12-16"]
    assert [s.name for s in space.snapshots] == names
    assert space.used == _du(tmp_path)[0]
    # du given every snapshot in one call counts a file for the first that has it
    assert [s.added for s in space.snapshots] == _du(*(tmp_path / n for n in names))
    assert [s.full_copy for s in space.snapshots] == [
        _du(tmp_path / n, links=True)[0] for n in names
    ]
    assert space.full_copies == sum(s.full_copy for s in space.snapshots)
    assert space.full_copies > space.used


def test_freed_counts_what_only_that_snapshot_holds(tmp_path):
    _snapshots(tmp_path)
    freed = {s.name: s.freed for s in count_task(tmp_path).snapshots}
    blocks = {name: (tmp_path / name).stat().st_blocks * 512 for name in
              ("2026-12-14/notes.txt", "2026-12-15/draft.txt", "2026-12-16/photos/b.jpg")}
    def dir_blocks(snapshot: Path) -> int:
        return sum(p.lstat().st_blocks * 512 for p in [snapshot, *snapshot.rglob("*")]
                   if p.is_dir())

    names = ("2026-12-14", "2026-12-15", "2026-12-16")
    dirs = {name: dir_blocks(tmp_path / name) for name in names}
    assert freed["2026-12-14"] == blocks["2026-12-14/notes.txt"] + dirs["2026-12-14"]
    assert freed["2026-12-15"] == blocks["2026-12-15/draft.txt"] + dirs["2026-12-15"]
    assert freed["2026-12-16"] == blocks["2026-12-16/photos/b.jpg"] + dirs["2026-12-16"]


def test_a_file_also_linked_from_another_task_is_not_freed(tmp_path):
    task = tmp_path / "task"
    only = _file(task / "2026-12-16" / "only.bin", 100_000)
    shared = _file(task / "2026-12-16" / "shared.bin", 100_000)
    (tmp_path / "other").mkdir()
    os.link(shared, tmp_path / "other" / "shared.bin")
    snapshot = count_task(task).snapshots[0]
    dir_blocks = (task / "2026-12-16").lstat().st_blocks * 512
    assert snapshot.freed == only.stat().st_blocks * 512 + dir_blocks


def test_a_file_linked_twice_within_one_snapshot_is_freed_once(tmp_path):
    first = _file(tmp_path / "2026-12-16" / "a.bin", 100_000)
    os.link(first, tmp_path / "2026-12-16" / "b.bin")
    snapshot = count_task(tmp_path).snapshots[0]
    dir_blocks = (tmp_path / "2026-12-16").lstat().st_blocks * 512
    assert snapshot.freed == first.stat().st_blocks * 512 + dir_blocks
    assert snapshot.added == snapshot.freed


def test_the_file_system_is_measured(tmp_path):
    space = count_task(tmp_path)
    assert space.snapshots == []
    assert space.store_size > 0 and 0 <= space.store_free <= space.store_size


def test_a_task_folder_that_cannot_be_read_raises(tmp_path):
    with pytest.raises(OSError):
        count_task(tmp_path / "missing")


# --- which rule keeps a snapshot ----------------------------------------------------


def test_kept_by_names_the_rules():
    today = date(2026, 12, 16)  # a Wednesday
    rules = kept_by(["2025-03-02", "2026-11-03", "2026-12-01", "2026-12-07", "2026-12-08",
                     "2026-12-10", "2026-12-14", "2026-12-16"], today)
    assert rules["2026-12-16"] == ["daily"]
    assert rules["2026-12-14"] == ["weekly", "daily"]   # this week's Monday
    assert rules["2026-12-07"] == ["weekly"]
    assert rules["2026-12-08"] == []                    # removed next time
    assert rules["2026-12-01"] == ["monthly", "weekly"]  # a Tuesday, the first of its week
    assert rules["2026-11-03"] == ["yearly", "monthly"]  # also the first of 2026
    assert rules["2025-03-02"] == ["yearly"]             # the first of 2025
    assert kept_by(["2026-12-10"], today)["2026-12-10"] == [
        "yearly", "monthly", "weekly", "daily"]


@pytest.mark.parametrize("weekday", range(7))
def test_a_weekly_backup_keeps_five_weeks_whatever_its_day(weekday):
    """Back up once a week and apply the retention each time, as a task does
    (#197: only the snapshots of a Monday were kept)."""
    day = date(2026, 6, 1) + timedelta(days=weekday)  # 2026-06-01 is a Monday
    left: list[str] = []
    for _ in range(26):
        left.append(day.isoformat())
        rules = kept_by(left, day)
        left = [n for n in left if rules[n]]
        day += timedelta(days=7)
    last = day - timedelta(days=7)
    assert left[-5:] == [(last - timedelta(days=7 * i)).isoformat() for i in range(4, -1, -1)]
    assert all("weekly" in rules[n] for n in left[-5:])


def test_a_missed_monday_leaves_the_next_snapshot_of_that_week():
    today = date(2026, 12, 16)  # a Wednesday
    rules = kept_by(["2025-01-01", "2026-01-01", "2026-12-01", "2026-12-06", "2026-12-08",
                     "2026-12-09", "2026-12-14"], today)
    assert rules["2026-12-08"] == ["weekly"]  # a Tuesday: no snapshot on Monday the 7th
    assert rules["2026-12-09"] == []
    assert rules["2026-12-06"] == []          # a Sunday belongs to the week before, of the 1st
    assert rules["2026-12-01"] == ["monthly", "weekly"]


# Per case which days, counted back from today, have a snapshot
_DAYS_BACK = {
    "a mix": [*range(0, 20), 26, 33, 40, 61, 75, 100, 200, 370, 400, 800, 2500],
    **{f"weekly, {i} days ago": list(range(i, 60, 7)) for i in range(7)},
    "every other day": list(range(0, 60, 2)),
    "some after today": [-9000, -400, -1, *range(0, 20), 40, 41],
}


@pytest.mark.parametrize("days_back", _DAYS_BACK.values(), ids=_DAYS_BACK.keys())
def test_kept_by_agrees_with_the_retention_script(tmp_path, days_back):
    if not shutil.which("bash") or not shutil.which("python3"):
        pytest.skip("the retention script needs bash and python3")
    today = date.today()
    names = sorted((today - timedelta(days=d)).isoformat() for d in days_back)
    for name in names:
        (tmp_path / "t" / name).mkdir(parents=True)
    subprocess.run(["bash", str(RETENTION_SCRIPT), "t", str(tmp_path), str(tmp_path / "log")],
                   check=True, capture_output=True)
    left = sorted(p.name for p in (tmp_path / "t").iterdir() if p.is_dir())
    assert left == sorted(n for n, rules in kept_by(names, today).items() if rules)


# --- a clock that is wrong (#217) ---------------------------------------------------


def _retention_on(day: str, tmp_path, names: list[str]) -> list[str]:
    """What the retention script leaves of the snapshots *names* when the clock says *day*."""
    fakes = tmp_path / "bin"
    fakes.mkdir()
    (fakes / "python3").write_text(f"""#!{sys.executable}
import datetime, sys
class Day(datetime.date):
    today = classmethod(lambda cls: cls.fromisoformat("{day}"))
datetime.date = Day
exec(sys.argv[2])
""")
    (fakes / "python3").chmod(0o755)
    for name in names:
        (tmp_path / "t" / name).mkdir(parents=True)
    subprocess.run(["bash", str(RETENTION_SCRIPT), "t", str(tmp_path), str(tmp_path / "log")],
                   env={**os.environ, "PATH": f"{fakes}{os.pathsep}{os.environ['PATH']}"},
                   check=True, capture_output=True)
    return sorted(p.name for p in (tmp_path / "t").iterdir() if p.is_dir())


@pytest.mark.parametrize("clock", ["2026-12-23", "2026-12-10", "2024-03-01", "1970-01-01"])
def test_a_clock_that_is_behind_costs_no_snapshot(tmp_path, clock):
    if not shutil.which("bash"):
        pytest.skip("the retention script needs bash")
    today = date(2026, 12, 24)
    names = [(today - timedelta(days=d)).isoformat() for d in range(800)]
    kept = sorted(n for n, rules in kept_by(names, today).items() if rules)
    left = _retention_on(clock, tmp_path, sorted({*kept, clock}))
    assert set(kept) <= set(left)
    # The pages say the same
    rules = kept_by(sorted({*kept, clock}), date.fromisoformat(clock))
    assert left == sorted(n for n, r in rules.items() if r)


def test_a_date_far_from_the_others_is_doubted():
    days = [f"2026-12-{d}" for d in range(18, 25)]
    message = doubtful_dates([*days, "2035-01-01"])
    assert "2026-12-24 and 2035-01-01" in message and "clock" in message
    # Not when the clock was right: every schedule runs once a year or more
    assert doubtful_dates(days) is None
    assert doubtful_dates(["2024-01-01", "2025-01-01", "2026-01-01"]) is None
    assert doubtful_dates(["2024-02-29", "2025-03-02"]) is not None
    assert doubtful_dates([]) is None
    # A folder that only looks like a date, and one that does not
    assert doubtful_dates(["2020-99-99", "2026-12-24", ".in-progress-2010-01-01"]) is None


def test_after_a_real_pause_the_retention_goes_on_by_itself():
    names = ["2020-05-01", *(f"2026-12-{d}" for d in range(10, 16))]
    assert doubtful_dates(names)
    assert doubtful_dates([*names, "2026-12-16"]) is None


# --- until when ---------------------------------------------------------------------


def test_retention_says_until_when_and_why():
    today = date(2026, 12, 16)  # a Wednesday
    kept = retention(["2021-06-01", "2025-03-02", "2026-11-03", "2026-12-01", "2026-12-07",
                      "2026-12-08", "2026-12-14", "2026-12-16"], today)
    assert kept["2026-12-16"]["until"] == "2026-12-22"           # daily: 6 days on
    assert kept["2026-12-14"]["until"] == "2027-01-17"           # weekly: the fifth Sunday
    assert kept["2026-12-07"]["until"] == "2027-01-10"
    assert kept["2026-12-01"]["until"] == "2027-12-31"           # monthly: 12 months on
    assert kept["2026-11-03"]["until"] == "2031-12-31"           # yearly wins over monthly
    assert kept["2021-06-01"]["until"] == "2026-12-31"           # its last year
    assert kept["2026-12-08"] == {"rules": [], "until": None}    # goes at the next backup
    assert [r["label"] for r in kept["2026-11-03"]["rules"]] == ["Yearly", "Monthly"]
    titles = [r["title"] for r in kept["2026-11-03"]["rules"]]
    assert titles == ["The first snapshot of 2026: kept for 6 years",
                      "The first snapshot of November 2026: kept for 13 months"]


def test_a_week_ends_on_the_same_day_whatever_day_its_snapshot_is_from():
    # Sunday the 13th, in the week of Monday the 7th; 2026-12-01 has the month
    kept = retention(["2026-01-01", "2026-12-01", "2026-12-13"], date(2026, 12, 21))
    assert kept["2026-12-13"] == {
        "rules": [{"rule": "weekly", "label": "Weekly",
                   "title": "The first snapshot of its week: kept for 5 weeks"}],
        "until": "2027-01-10"}


def test_the_month_after_december_is_counted_right():
    kept = retention(["2026-02-01"], date(2026, 2, 1))
    assert kept["2026-02-01"]["until"] == "2031-12-31"
    kept = retention(["2025-01-01", "2025-12-01", "2026-01-05"], date(2026, 1, 5))
    assert kept["2025-12-01"]["until"] == "2026-12-31"


def test_the_date_agrees_with_kept_by_on_every_day():
    """Run the retention day by day as the script does, removing what no rule
    keeps: a snapshot stays through its date and goes the day after."""
    start = date(2026, 12, 16)
    names = sorted({(start - timedelta(days=d)).isoformat()
                    for d in [*range(0, 45), 60, 75, 100, 200, 340, 370, 400, 800, 1500, 2100]})
    until = {n: r["until"] for n, r in retention(names, start).items()}
    left, day = [n for n in names if until[n]], start
    last = max(date.fromisoformat(u) for u in until.values() if u)
    while left:
        rules = kept_by(left, day)
        for name in left:
            assert bool(rules[name]) == (day.isoformat() <= until[name]), (name, day)
        left = [n for n in left if rules[n]]
        day += timedelta(days=1)
    assert day == last + timedelta(days=2)   # the last one went the day after its date


# --- the step -----------------------------------------------------------------------


def _task(tmp_path, runner):
    (tmp_path / "remote").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    return BackupTask(
        task={"name": "t", "dir_source": str(tmp_path / "src"), "excludes": []},
        dir_local=str(tmp_path / "local"), dir_remote=str(tmp_path / "remote"),
        work_dir=tmp_path, runner=runner,
    )


def test_the_space_step_counts_after_the_sync(tmp_path, fake_runner):
    _snapshots(tmp_path / "local" / "t")
    status = _task(tmp_path, fake_runner()).start()
    assert status["success"] is True
    step = status["steps"][-1]
    assert step["step"] == "space" and step["success"] is True
    assert [s["name"] for s in status["space"]["snapshots"]] == [
        "2026-12-14", "2026-12-15", "2026-12-16"]


def test_a_failed_count_does_not_fail_the_task(tmp_path, fake_runner):
    (tmp_path / "local").mkdir()  # the backup made no task folder
    status = _task(tmp_path, fake_runner()).start()
    assert status["success"] is True
    step = status["steps"][-1]
    assert step["step"] == "space" and step["success"] is False
    assert "Could not count the space" in Path(step["file_log"]).read_text()
    assert "space" not in status
    assert run_failed([status], []) is False


# --- stored with the run ------------------------------------------------------------


def _counted(db, task="t", dt=1000.0, snapshots=("2026-12-15", "2026-12-16")):
    status = make_task_status(task)
    status["steps"].append(make_step("space", True))
    status["space"] = {
        "used": 300, "full_copies": 500, "store_size": 10_000, "store_free": 4_000,
        "dt_counted": dt,
        "snapshots": [{"name": n, "added": 100 + i, "freed": 50, "full_copy": 250}
                      for i, n in enumerate(snapshots)],
    }
    db.add_task_run(status)


def test_the_count_is_stored_with_the_run(db):
    _counted(db)
    assert db.last_space() == {"t": {"dt_counted": 1000.0, "used": 300, "full_copies": 500,
                                     "snapshots": 2, "store_size": 10_000, "store_free": 4_000}}
    assert [s["snapshot"] for s in db.snapshot_space("t")] == ["2026-12-16", "2026-12-15"]


def test_the_next_count_replaces_the_snapshots_and_keeps_the_history(db):
    _counted(db, dt=1000.0, snapshots=("2026-12-15", "2026-12-16"))
    _counted(db, dt=2000.0, snapshots=("2026-12-16", "2026-12-17"))
    assert db.last_space()["t"]["dt_counted"] == 2000.0
    assert [s["snapshot"] for s in db.snapshot_space("t")] == ["2026-12-17", "2026-12-16"]
    assert db.db.execute("SELECT COUNT(*) FROM space_count").fetchone()[0] == 2


def test_a_run_stopped_while_it_counted_is_not_an_interrupted_run(db):
    status = make_task_status("t")
    status["step"] = {"step": "space", "dt_start": status["dt_task_start"] + 60}
    db.open_run(status)
    assert db.close_interrupted_runs(lambda lock: False) == []
    rows = db.db.execute(
        "SELECT id_step, success_task, success_step, skip_reason, interrupted FROM task_run"
    ).fetchall()
    assert [r[0] for r in rows] == ["backup", "retention", "sync", "space"]
    assert all(r[1] == 1 and r[4] == 0 for r in rows)
    assert rows[-1][2:4] == (0, INTERRUPTED_STEP)
    assert db.db.execute("SELECT COUNT(*) FROM notice").fetchone()[0] == 0


def test_a_failed_count_alone_is_no_failure_to_email():
    status = make_task_status("t")
    status["steps"].append(make_step("space", False))
    assert run_failed([status], []) is False
    status["steps"][2]["success"] = False
    assert run_failed([status], []) is True


# --- the web UI ---------------------------------------------------------------------


def test_format_bytes():
    assert [format_bytes(n) for n in (None, 512, 340_000_000, 1_234_567_890, 12_000_000_000_000)] \
        == ["—", "512 B", "340 MB", "1.2 GB", "12 TB"]


def test_the_task_table_shows_the_space(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        _counted(db, task="t0")
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'href="/dashboard/space/t0"' in html
    assert 'title="As full copies: 500 B">300 B</a>' in html


def test_the_space_page_lists_the_snapshots(app, client):
    today = date.today()
    names = [(today - timedelta(days=d)).isoformat() for d in (1, 0)]
    with LogDB(str(app.config["DB_PATH"])) as db:
        _counted(db, task="t0", snapshots=names)
    html = client.get("/dashboard/space/t0").get_data(as_text=True)
    assert "300 B" in html and "500 B" in html          # on the disk, as full copies
    # Saved: the full copies (500) less what the snapshots take together (100 + 101)
    assert '<div class="fs-4 fw-semibold text-success">299 B</div>' in html
    assert ">60% of the full copies<" in html
    assert html.index(names[1]) < html.index(names[0])   # newest first
    assert '<span class="badge rule-daily me-1">Daily</span>' in html
    assert "a snapshot of the last 7 days" in html       # what the badges mean, below the table
    assert f"until {retention(names)[names[1]]['until']}" in html
    assert 'user/retention/#retention-policy"' in html


def test_the_space_page_before_any_count(client):
    html = client.get("/dashboard/space/t0").get_data(as_text=True)
    assert "has not been counted yet" in html


def test_nothing_is_saved_by_a_single_snapshot(app, client):
    """The task folder holds logs next to its snapshots: with one snapshot it
    takes more than the snapshot as a full copy, and nothing is saved."""
    with LogDB(str(app.config["DB_PATH"])) as db:
        _counted(db, task="t0", snapshots=[date.today().isoformat()])
        db.db.execute("UPDATE snapshot_space SET added = full_copy")
        db.db.execute("UPDATE space_count SET full_copies = 250, used = 260")
        db.db.commit()
    html = client.get("/dashboard/space/t0").get_data(as_text=True)
    assert '<div class="fs-4 fw-semibold text-success">0 B</div>' in html
    assert ">0% of the full copies<" in html
