"""Where the space goes, on the remote store, counted over SSH (#58)."""

import email
import email.policy
import re
import shutil
import subprocess
import sys

import pytest
import yaml

from backup_server.backup_task import BackupTask
from backup_server.database import LOCAL, REMOTE, LogDB
from backup_server.mail_server import MailServer
from backup_server.space import REMOTE_SCRIPT, count_task, parse_remote
from tests.helpers import make_step, make_task_status
from tests.test_storage_insight import _snapshots
from web.store import check_store, remote_store

NOW = 2_000_000_000.0
DAY = 86400.0
GB = 1_000_000_000
SIZE = 1000 * GB
NAMES = ["2026-12-14", "2026-12-15", "2026-12-16"]


def _run_script(task_dir) -> str:
    if sys.platform != "linux" or not shutil.which("sh"):
        pytest.skip("needs sh with GNU or BusyBox tools")
    return subprocess.run(["sh", "-s", "--", str(task_dir)], input=REMOTE_SCRIPT,
                          capture_output=True, text=True, check=True).stdout


# --- counting over SSH: the script and what it prints -------------------------------


def test_the_script_counts_what_the_local_count_counts(tmp_path):
    _snapshots(tmp_path)
    remote = parse_remote(_run_script(tmp_path), NOW)
    local = count_task(tmp_path).as_dict()
    assert remote["errors"] == []
    for key in ("used", "full_copies", "store_size"):
        assert remote[key] == local[key], key
    # The free space is the disk's as it is now: other processes may write between the two counts
    assert remote["store_free"] == pytest.approx(local["store_free"], abs=local["store_size"] / 100)
    assert remote["snapshots"] == local["snapshots"]
    assert remote["dt_counted"] == NOW


def test_the_script_says_when_the_folder_is_missing(tmp_path):
    remote = parse_remote(_run_script(tmp_path / "gone"), NOW)
    assert remote["used"] is None and remote["snapshots"] == []
    assert remote["errors"] == [f"Could not count the task folder: cannot open {tmp_path}/gone"]


def test_a_task_without_snapshots_has_only_its_size(tmp_path):
    (tmp_path / "backup.log").write_text("x")
    remote = parse_remote(_run_script(tmp_path), NOW)
    assert remote["errors"] == [] and remote["snapshots"] == []
    assert remote["used"] > 0 and remote["full_copies"] is None


def test_parse_remote_reads_the_figures_in_kilobytes():
    remote = parse_remote(
        "df 1000 400\nused 300\nadded 2026-12-15 200\nadded 2026-12-16 100\n"
        "full 2026-12-15 200\nfull 2026-12-16 250\nfreed 2026-12-15 50\nfreed 2026-12-16 100\n",
        NOW,
    )
    assert (remote["store_size"], remote["store_free"]) == (1_024_000, 409_600)
    assert remote["used"] == 307_200 and remote["full_copies"] == 460_800
    assert remote["snapshots"][0] == {"name": "2026-12-15", "added": 204_800,
                                      "freed": 51_200, "full_copy": 204_800}
    assert remote["errors"] == []


def test_parse_remote_names_what_it_could_not_count():
    remote = parse_remote(
        "df 1000 400\nused 300\nadded 2026-12-15 200\n"
        "error full du: invalid option -- 'l'\nerror freed find: bad\n",
        NOW,
    )
    assert remote["errors"] == [
        "Could not count the size as full copies: du: invalid option -- 'l'",
        "Could not count what deleting a snapshot would free: find: bad",
    ]
    assert remote["full_copies"] is None
    assert remote["snapshots"] == [{"name": "2026-12-15", "added": 204_800,
                                    "freed": None, "full_copy": None}]
    assert remote["used"] == 307_200


def test_parse_remote_ignores_noise_and_reports_a_bad_number():
    remote = parse_remote("Welcome to the box\nused lots\nadded notadate 5\n", NOW)
    assert remote["used"] is None and remote["snapshots"] == []
    assert remote["errors"] == ["Could not read the count: used lots"]


# --- the step -----------------------------------------------------------------------


def _task(tmp_path, runner, dir_remote=None):
    (tmp_path / "remote").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    return BackupTask(
        task={"name": "t", "dir_source": str(tmp_path / "src"), "excludes": []},
        dir_local=str(tmp_path / "local"),
        dir_remote=dir_remote or str(tmp_path / "remote"),
        work_dir=tmp_path, runner=runner,
    )


def test_a_remote_on_a_local_path_is_counted_as_the_local_store(tmp_path, fake_runner):
    _snapshots(tmp_path / "local" / "t")
    _snapshots(tmp_path / "remote" / "t")
    status = _task(tmp_path, fake_runner()).start()
    remote = status["space_remote"]
    assert remote["errors"] == []
    assert [s["name"] for s in remote["snapshots"]] == NAMES
    assert remote["used"] == count_task(tmp_path / "remote" / "t").used


def test_a_remote_over_ssh_runs_the_script_there(tmp_path):
    _snapshots(tmp_path / "local" / "t")
    calls = []

    def runner(cmd, **kwargs):
        calls.append((cmd, kwargs))
        out = "df 1000 400\nused 300\n" if kwargs.get("input") == REMOTE_SCRIPT else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    status = _task(tmp_path, runner, "me@nas:/backups/").start()
    cmd, kwargs = next(c for c in calls if c[1].get("input") == REMOTE_SCRIPT)
    assert cmd[0] == "ssh" and cmd[-2:] == ["me@nas", "sh -s -- /backups/t"]
    assert status["space_remote"]["used"] == 307_200
    assert status["space_remote"]["store_free"] == 409_600
    assert status["success"] is True


def test_a_remote_that_cannot_be_reached_is_an_error_not_a_failure(tmp_path):
    _snapshots(tmp_path / "local" / "t")

    def runner(cmd, **kwargs):
        if kwargs.get("input") == REMOTE_SCRIPT:
            return subprocess.CompletedProcess(cmd, 255, stdout="",
                                               stderr="ssh: connect to host nas: timed out\n")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    status = _task(tmp_path, runner, "me@nas:/backups").start()
    assert status["success"] is True
    assert status["steps"][-1]["success"] is True
    assert status["space_remote"]["errors"] == [
        "Could not count the space on nas: ssh: connect to host nas: timed out"]


def test_the_remote_is_not_counted_when_the_sync_failed(tmp_path):
    _snapshots(tmp_path / "local" / "t")
    _snapshots(tmp_path / "remote" / "t")

    def runner(cmd, **kwargs):
        failed = any("sync_backup_to_remote" in str(part) for part in cmd)
        return subprocess.CompletedProcess(cmd, 1 if failed else 0, stdout="",
                                           stderr="sync broke" if failed else "")

    status = _task(tmp_path, runner).start()
    assert [s["step"] for s in status["steps"]][-2:] == ["sync", "space"]
    assert status["steps"][-2]["success"] is False
    assert "space" in status and "space_remote" not in status


# --- stored with the run ------------------------------------------------------------


def _counted(db, task="t", dt=1000.0, errors=(), local=True, **figures):
    status = make_task_status(task)
    status["steps"].append(make_step("space", True))
    if local:
        status["space"] = {"used": 1, "full_copies": 1, "store_size": 1, "store_free": 1,
                           "dt_counted": dt, "snapshots": []}
    status["space_remote"] = {
        "used": 300, "full_copies": 500, "store_size": SIZE, "store_free": 400 * GB,
        "dt_counted": dt, "errors": list(errors),
        "snapshots": [{"name": n, "added": 100, "freed": None, "full_copy": 250}
                      for n in ("2026-12-15", "2026-12-16")],
        **figures,
    }
    db.add_task_run(status)


def test_the_remote_count_is_stored_apart_from_the_local(db):
    _counted(db, errors=["Could not count what deleting a snapshot would free: x"])
    assert db.last_space(LOCAL)["t"]["used"] == 1
    remote = db.last_space(REMOTE)["t"]
    assert remote["used"] == 300 and remote["snapshots"] == 2
    assert remote["errors"] == ["Could not count what deleting a snapshot would free: x"]
    assert [s["freed"] for s in db.snapshot_space("t", REMOTE)] == [None, None]
    assert [s["snapshot"] for s in db.snapshot_space("t", REMOTE)] == ["2026-12-16", "2026-12-15"]


def test_a_figure_not_counted_is_stored_as_none(db):
    _counted(db, used=None, store_size=None, store_free=None)
    assert db.last_space(REMOTE)["t"]["used"] is None
    assert db.store_samples(0, REMOTE) == []


# --- the remote store on the dashboard ----------------------------------------------


def _config(app):
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "email_sender": "me@x", "email_report": "you@x",
        "tasks": [{"name": "photos", "dir_source": "/s"}],
    }))
    app.config.update(SMTP_HOST="mail.example.com", SMTP_PASSWORD="pw")


def _remote_counts(app, frees, errors=()):
    """A count of photos on the remote store at each (days ago, free bytes)."""
    with LogDB(str(app.config["DB_PATH"])) as db:
        with db.db:
            for days_ago, free in frees:
                db._insert_space("photos", {
                    "used": 300 * GB, "full_copies": 900 * GB, "store_size": SIZE,
                    "store_free": free, "dt_counted": NOW - days_ago * DAY, "snapshots": [],
                    "errors": list(errors),
                }, REMOTE)


def test_the_remote_store_has_its_own_pace(app):
    _config(app)
    _remote_counts(app, [(d, 40 * GB + d * GB) for d in range(10, -1, -1)])
    store = remote_store(app, NOW)
    assert store["which"] == "remote" and store["free"] == 40 * GB
    assert store["days_left"] == 40 and store["backups"] == 300 * GB
    assert store["uncounted"] == []


def test_the_dashboard_shows_the_remote_store(app, client, monkeypatch):
    _config(app)
    _remote_counts(app, [(d, 9 * GB + d * GB) for d in range(10, -1, -1)],
                   errors=["Could not count the size as full copies: x"])
    monkeypatch.setattr("web.store.time.time", lambda: NOW)
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'id="remote-store"' in html and 'id="local-store"' not in html
    assert "Remote store" in html
    assert 'id="remote-store-warning"' in html
    assert "The remote store is full in about 9 days" in html
    assert "Not all could be counted for" in html and "/dashboard/space/photos?store=remote" in html


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(MailServer, "send", lambda self, sender, recipients, msg: sent.append(
        (recipients, email.message_from_string(msg, policy=email.policy.default))))
    return sent


def test_the_remote_store_warns_on_its_own(app, mail):
    _config(app)
    _remote_counts(app, [(d, (10 + d) * GB) for d in range(10, -1, -1)])
    assert check_store(app, NOW) is True
    assert [m["Subject"] for _, m in mail] == [
        "Remote backup store almost full: full in about 10 days"]
    text = mail[0][1].get_body(("plain",)).get_content()
    html = mail[0][1].get_body(("html",)).get_content()
    assert "the remote backup store is full in about 10 days" in text
    assert "The remote store is full in about 10 days" in html
    with LogDB(str(app.config["DB_PATH"])) as db:
        assert db.store_warning(REMOTE) == (NOW, NOW)
        assert db.store_warning(LOCAL) == (None, None)
    assert check_store(app, NOW + 3600) is False


# --- the task page ------------------------------------------------------------------


def _space_page(client, store=None) -> str:
    return client.get("/dashboard/space/t" + (f"?store={store}" if store else "")).get_data(
        as_text=True)


def _chosen(html: str) -> str:
    """The store the choice at the top says is shown."""
    choice = html[html.index('id="store-choice"'):]
    (shown,) = re.findall(r'<a [^>]*aria-current="page"[^>]*>(.*?)</a>',
                          choice[:choice.index("</nav>")], re.S)
    return "remote" if "Remote store" in shown else "local"


def test_the_space_page_shows_the_store_that_is_chosen(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        _counted(db)
        db.db.execute("UPDATE remote_space_count SET used = 7000000000")
        db.db.commit()
    for store, chosen in ((None, "local"), ("local", "local"), ("other", "local"),
                          ("remote", "remote")):
        html = _space_page(client, store)
        assert _chosen(html) == chosen
        assert html.count('id="space-summary"') == html.count('<table') == 1
        assert ("7.0 GB" in html) is (chosen == "remote")
        assert ("of t on the remote store" in html) is (chosen == "remote")  # the title


def test_what_could_not_be_counted_shows_with_the_remote_store_and_a_mark_on_the_choice(
        app, client):
    error = "Could not count what deleting a snapshot would free: find: bad"
    with LogDB(str(app.config["DB_PATH"])) as db:
        _counted(db, errors=[error])
    remote, local = _space_page(client, "remote"), _space_page(client)
    assert 'id="count-errors"' in remote and error in remote
    assert 'id="remote-incomplete"' not in remote
    assert 'id="count-errors"' not in local and error not in local
    assert 'id="remote-incomplete"' in local and "Not everything could be counted" in local


def test_a_complete_count_has_no_mark(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        _counted(db)
    assert 'id="remote-incomplete"' not in _space_page(client)


def test_the_space_page_before_a_remote_count(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        status = make_task_status("t")
        status["space"] = {"used": 1, "full_copies": 1, "store_size": 1, "store_free": 1,
                           "dt_counted": 1000.0, "snapshots": []}
        db.add_task_run(status)
    assert 'id="space-summary"' in _space_page(client)
    html = _space_page(client, "remote")
    assert _chosen(html) == "remote" and 'id="space-summary"' not in html
    assert "It is counted after each sync that succeeds." in html


def test_nothing_saved_is_shown_when_a_figure_is_missing(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        _counted(db, full_copies=None)
    html = _space_page(client, "remote")
    assert 'id="space-summary"' in html and "% of the full copies" not in html
