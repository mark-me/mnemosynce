"""Make the screenshots of the web UI in the user guide.

Run from the repository, after a change to a screen and before each release::

    uv run --extra screenshots playwright install chromium   # once
    uv run --extra screenshots python docs-site/screenshots.py

It starts the web app on demo data, opens each screen in a headless Chromium
(Playwright), in the light and the dark theme, and saves them as WebP in
``docs/images/screens/``, as ``<name>-light.webp`` and
``<name>-dark.webp``. A screen that does not open, or a page that logs a
script error, fails the run, as does a set of screenshots larger than
``MAX_TOTAL`` together. ``--only NAME`` makes the screenshots of one screen.
``--serve`` makes none and keeps the demo app running, for
``tests/test_accessibility.py``.

The demo data is made up: tasks such as ``photos`` from ``laptop.example`` to a
remote store on ``nas.example``, with a run history and snapshots. The clock
stands still at ``NOW``, in the app (time-machine) and in the browser, so the
same app gives the same screenshots. The app runs in a mount namespace of its
own (``unshare``) with an empty ``/srv``, so the demo's folders have the paths
a reader would have, such as ``/srv/backups``, and nothing of this machine
is in a screenshot.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = HERE / "docs" / "images" / "screens"
MAX_TOTAL = 3 * 1024 * 1024
WIDTH, HEIGHT = 1100, 760
QUALITY = 80
SAME_PIXELS = 50
ZONE = "Europe/Amsterdam"
# A Monday evening; in the demo's zone, which time-machine then sets as the local one
NOW = datetime(2027, 3, 15, 21, 40, tzinfo=ZoneInfo(ZONE))
SRV = Path("/srv")
DATA = SRV / "mnemosynce"
STORE = SRV / "backups"
REMOTE = "backup@nas.example:/volume1/backups"
LOGIN = ("admin", "demo-password-for-screenshots")
INSIDE = "MNEMOSYNCE_SCREENSHOTS_INSIDE"

CONFIG = """\
# Mnemosynce: what to back up, and where to
dir_backup_local: /srv/backups
dir_backup_remote: backup@nas.example:/volume1/backups
email_sender: backups@example.com
email_report: me@example.com
email_when: failures

# Every night at three, unless a task has its own schedule
schedule:
  cron: "0 3 * * *"
  enabled: true

tasks:
  # The pictures on the laptop, over SSH
  - name: photos
    dir_source: me@laptop.example:/home/me/Pictures/
    excludes:
      - "*.tmp"
      - .thumbnails/

  - name: documents
    dir_source: /srv/documents/

  # Nextcloud's files, and its database dumped first
  - name: nextcloud
    dir_source: /srv/nextcloud/
    before_backup:
      postgres:
        container: nextcloud-db
        database: nextcloud
    schedule:
      cron: "30 2 * * *"
      enabled: true
    sync_bandwidth_limit: 5M

  - name: home-assistant
    dir_source: /srv/home-assistant/
    before_backup:
      sqlite:
        file: /srv/home-assistant/home-assistant_v2.db
    schedule:
      cron: "0 4 * * 0"
      enabled: true
"""

TASKS = {   # name: (the hour and minute it runs at, the days of the week or None)
    "photos": ((3, 0), None),
    "documents": ((3, 0), None),
    "nextcloud": ((2, 30), None),
    "home-assistant": ((4, 0), {6}),
}
SOURCES = {
    "photos": {
        "2026/holiday/beach.jpg": 2_400_000, "2026/holiday/dunes.jpg": 2_100_000,
        "2026/birthday/cake.jpg": 1_800_000, "2027/snow/garden.jpg": 2_600_000,
        "2027/snow/street.jpg": 2_300_000, "scans/passport.pdf": 900_000,
    },
    "documents": {
        "taxes/2026/return.pdf": 300_000, "taxes/2026/receipts.xlsx": 120_000,
        "house/mortgage.pdf": 450_000, "house/insurance.pdf": 210_000,
        "letters/landlord.odt": 40_000, "notes.md": 6_000,
    },
    "nextcloud": {
        "data/me/files/Projects/plan.odt": 80_000, "data/me/files/Projects/budget.ods": 60_000,
        "data/me/files/Photos/cat.jpg": 1_500_000, "config/config.php": 4_000,
        "nextcloud.sql": 3_200_000,
    },
    "home-assistant": {
        "configuration.yaml": 3_000, "automations.yaml": 9_000, "secrets.yaml": 1_000,
        "home-assistant_v2.db.backup": 5_400_000,
    },
}
ARRIVALS = {   # files that appear on a day, or are gone after one: (size, from, until)
    "photos": {"2027/spring/tulips.jpg": (2_200_000, "2027-03-13", None),
               "2027/spring/blossom.jpg": (2_000_000, "2027-03-14", None)},
    "documents": {"taxes/2027/return.pdf": (320_000, "2027-03-10", None),
                  "taxes/2027/salary.pdf": (90_000, "2027-03-12", None),
                  "letters/bank.odt": (35_000, "2027-03-13", None),
                  "drafts/old-notes.md": (5_000, None, "2027-03-11"),
                  "drafts/todo.md": (2_000, None, "2027-03-11")},
    "nextcloud": {}, "home-assistant": {},
}
CHANGES = {   # files that change now and then, so the snapshots differ
    "photos": ["2027/snow/garden.jpg", "scans/passport.pdf"],
    "documents": ["notes.md", "taxes/2026/receipts.xlsx"],
    "nextcloud": ["nextcloud.sql", "data/me/files/Projects/plan.odt"],
    "home-assistant": ["home-assistant_v2.db.backup", "automations.yaml"],
}


# --- the demo data ------------------------------------------------------------


def _write(path: Path, size: int, seed: str, moment: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    block = (seed.encode() * (1 + 4096 // max(1, len(seed))))[:4096]
    with path.open("wb") as fh:
        for _ in range(size // 4096):
            fh.write(block)
        fh.write(block[: size % 4096])
    os.utime(path, (moment.timestamp(), moment.timestamp()))


def _vary(text: str, spread: int) -> int:
    """A number from 0 to *spread* that depends on *text* only."""
    return sum(text.encode()) * 7919 % (spread + 1)


def _files(task: str, day: date) -> dict[str, int]:
    """The files of *task* on *day*, with their sizes."""
    files = dict(SOURCES[task])
    for name, (size, since, until) in ARRIVALS[task].items():
        if (since is None or day.isoformat() >= since) and (until is None
                                                             or day.isoformat() <= until):
            files[name] = size
    return files


def _snapshot_days(task: str) -> list[date]:
    """The snapshots the retention rules keep of a year of backups."""
    from backup_server.retention import kept_by

    (_, days) = TASKS[task]
    today = NOW.date()
    candidates = [today - timedelta(days=n) for n in range(400)]
    if days:
        candidates = [d for d in candidates if d.weekday() in days]
    names = [d.isoformat() for d in candidates]
    kept = kept_by(names, today=today)
    return sorted(date.fromisoformat(n) for n, rules in kept.items() if rules)


def make_sources() -> None:
    for task in SOURCES:
        if task == "photos":
            continue   # on the laptop
        for name, size in _files(task, NOW.date()).items():
            moment = NOW - timedelta(hours=2 + _vary(name, 200))
            _write(SRV / task / name, size, f"{task}/{name}/now", moment)


def make_snapshots() -> dict[str, list[str]]:
    """The snapshots in the local store, with unchanged files as hard links."""
    made = {}
    for task in SOURCES:
        task_dir = STORE / task
        previous: Path | None = None
        names = []
        ((hour, minute), _) = TASKS[task]
        for day in _snapshot_days(task):
            snap = task_dir / day.isoformat()
            taken = datetime(day.year, day.month, day.day, hour, minute, tzinfo=NOW.tzinfo)
            for name, size in _files(task, day).items():
                changes = name in CHANGES[task] and (day.toordinal() % 3 == 0)
                if previous is not None and not changes and (previous / name).exists():
                    (snap / name).parent.mkdir(parents=True, exist_ok=True)
                    os.link(previous / name, snap / name)
                else:
                    edited = taken - timedelta(hours=3 + _vary(f"{name}{day}", 20))
                    _write(snap / name, size + (day.toordinal() % 7) * 1000, f"{name}{day}",
                           edited)
            for folder in sorted((p for p in snap.rglob("*") if p.is_dir()), reverse=True):
                os.utime(folder, (taken.timestamp(), taken.timestamp()))
            os.utime(snap, (taken.timestamp(), taken.timestamp()))
            previous = snap
            names.append(snap.name)
        made[task] = names
        # Sent to the remote store: all but the newest of a task that failed
        sent = names if task != "photos" else names[:-1]
        (task_dir / "synced_remote.lst").write_text(
            "".join(f"{REMOTE}/{task} {n}\n" for n in sent))
    return made


def _status(task: str, start: datetime, ok: bool, snapshots: list[str], *,
            message: str | None = None) -> dict:
    """A run of *task* as the engine stores it, with the space counted."""
    size = sum(SOURCES[task].values())
    jitter = _vary(f"{task}{start}", 60)
    durations = {"backup": 95 + len(task) * 17 + jitter, "retention": 3 + jitter % 4,
                 "sync": 140 + len(task) * 9 + jitter * 2, "space": 6 + jitter % 5}
    steps, at = [], start.timestamp()
    for step, seconds in durations.items():
        failed = not ok and step == "backup"
        steps.append({
            "step": step, "dir_from": f"/srv/{task}/", "dir_to": f"/srv/backups/{task}",
            "success": not failed, "dt_start": at, "dt_end": at + seconds,
            "time_elapsed": str(timedelta(seconds=seconds)).rjust(8, "0"),
            **({"message": message} if failed else {}),
        })
        at += seconds
        if failed:
            for rest in list(durations)[list(durations).index(step) + 1:]:
                steps.append({"step": rest, "success": None, "dt_start": None, "dt_end": None,
                              "skip_reason": "Previous step failed"})
            break
    status = {"name": task, "success": ok, "dt_task_start": start.timestamp(),
              "dt_task_end": at, "steps": steps}
    if ok:
        count = len(snapshots)
        space = {
            "used": int(size * (1.6 + count * 0.05)), "full_copies": size * count,
            "store_size": 4_000_000_000_000, "store_free": 2_350_000_000_000 - int(
                (NOW - start).days * -1_500_000_000),
            "dt_counted": at,
            "snapshots": [{"name": n,
                           "added": size * (4 + _vary(n, 14)) // 100 if i else size,
                           "freed": size * (1 + _vary(n + task, 9)) // 100 if i else 0,
                           "full_copy": size}
                          for i, n in enumerate(snapshots)],
        }
        status["space"] = space
        status["space_remote"] = {**space, "store_size": 8_000_000_000_000,
                                  "store_free": 5_100_000_000_000 - int(
                                      (NOW - start).days * -2_000_000_000),
                                  "errors": []}
    return status


def make_history(snapshots: dict[str, list[str]]) -> None:
    from backup_server.database import LogDB

    with LogDB(str(DATA / "log.db")) as log_db:
        for back in range(45, -1, -1):
            day = NOW.date() - timedelta(days=back)
            for task, ((hour, minute), days) in TASKS.items():
                if days and day.weekday() not in days:
                    continue
                start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=NOW.tzinfo)
                if start > NOW:
                    continue
                kept = [s for s in snapshots[task] if s <= day.isoformat()]
                failed = task == "photos" and back in (0, 9)
                log_db.add_task_run(_status(
                    task, start, not failed, kept,
                    message="ssh: connect to host laptop.example port 22: No route to host"))
        # The one from before the taxes were tidied up
        from backup_server import pins

        pins.write(STORE / "documents", {snapshots["documents"][-6]: "before I tidied up"})
        # A run the server missed, and a restore and a check by hand
        log_db.add_missed_run("documents", (NOW - timedelta(days=2, hours=18)).timestamp(), "down")
        snap = snapshots["documents"][-2]
        restore = log_db.start_restore("documents", (NOW - timedelta(days=3)).timestamp(), snap,
                                       "taxes/2026", "/srv/documents/taxes/2026", "copy")
        log_db.end_restore(restore, {"success": True, "dt_end": (NOW - timedelta(days=3))
                                     .timestamp() + 4, "files": 2, "bytes": 420_000,
                                     "message": None})
        check = log_db.start_check("nextcloud", (NOW - timedelta(days=14)).timestamp(),
                                   snapshots["nextcloud"][-15], "remote", monthly=True)
        log_db.end_check(check, {
            "dt_end": (NOW - timedelta(days=14)).timestamp() + 310, "success": False,
            "completed": True, "stopped": False, "files": 214, "bytes": 4_844_000,
            "faults": 1, "changed": 0, "more": 0, "message": "1 difference: 1 different",
            "differences": [{"path": "data/me/files/Photos/cat.jpg", "kind": "different"}],
        })
        _try_restores(log_db, snapshots)


def _try_restores(log_db, snapshots: dict[str, list[str]]) -> None:
    """The trials of a restore after that check: each task, and the copy of the settings."""
    good = {"success": True, "completed": True, "stopped": False, "nothing": False, "faults": 0,
            "differences": [], "databases": []}
    files = {
        "nextcloud": ["data/me/files/Documents/insurance.pdf", "data/me/files/Notes/garden.md",
                      "data/me/files/Photos/cat.jpg", "data/me/files/Photos/harbour.jpg",
                      "config/config.php"],
        "documents": ["taxes/2026/return.pdf", "letters/school.odt", "recipes/bread.md"],
    }
    began = NOW - timedelta(days=14) + timedelta(minutes=6)
    for minutes, (task, paths) in enumerate(files.items()):
        id_trial = log_db.trials.start(task, (began + timedelta(minutes=minutes)).timestamp(),
                                  monthly=True)
        databases = [{"path": "data/me/files/Notes/notes.sqlite3", "state": "sound", "message":
                      "data/me/files/Notes/notes.sqlite3 opens and is sound: 6 tables, 1.4 MB"}]
        snapshot = max(one for one in snapshots[task] if one <= began.date().isoformat())
        text = f"{len(paths)} files came back from snapshot {snapshot}, " \
               "all the same as here"
        log_db.trials.end(id_trial, {
            **good, "dt_end": (began + timedelta(minutes=minutes, seconds=9)).timestamp(),
            "files": len(paths), "paths": paths,
            "databases": databases if task == "nextcloud" else [],
            "message": f"{text}; 1 database: 1 sound" if task == "nextcloud" else text})
    began += timedelta(minutes=len(files))
    log_db.trials.end(log_db.trials.start("", began.timestamp(), monthly=True), {
        **good, "dt_end": began.timestamp() + 2, "message":
        "The copy of the settings came back and opens: 3 tasks, 2 SSH keys and 41 runs"})


def _key_pair(seed: str, comment: str = "") -> tuple[bytes, str]:
    """An ed25519 key pair made from *seed*, so every run shows the same keys:
    the private key in OpenSSH's format, and the public key's line."""
    import hashlib

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(seed.encode()).digest())
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                           serialization.PublicFormat.OpenSSH).decode()
    return private, f"{public} {comment}".strip() + "\n"


def make_keys() -> None:
    from config import key_hosts

    ssh = DATA / "ssh"
    ssh.mkdir(parents=True, exist_ok=True)
    for name in ("laptop", key_hosts.REMOTE_STORE_KEY):
        private, public = _key_pair(f"key {name}", "mnemosynce@homeserver")
        (ssh / name).write_bytes(private)
        (ssh / name).chmod(0o600)
        (ssh / f"{name}.pub").write_text(public)
    key_hosts.tie(ssh, "laptop", ["laptop.example"])
    key_hosts.tie(ssh, key_hosts.REMOTE_STORE_KEY, ["nas.example"])
    (ssh / "known_hosts").write_text("".join(
        f"{host} {_key_pair(f'host {host}')[1]}" for host in ("laptop.example", "nas.example")))
    key_hosts.write_ssh_config(ssh)


def make_config(app) -> None:
    """The configuration, with a history: the wizard, the task form, the editor."""
    import time_machine

    from web.config_history import write_config
    from web.setup_state import mark_connection_tested, mark_setup_complete

    path = DATA / "backup_config.yml"
    first = CONFIG.split("  - name: home-assistant")[0]
    steps = [
        (NOW - timedelta(days=60, hours=7, minutes=28),
         first.replace("\n    sync_bandwidth_limit: 5M", ""), "setup"),
        (NOW - timedelta(days=41, hours=1, minutes=3), first, "editor"),
        (NOW - timedelta(days=12, hours=12, minutes=35), CONFIG, "task_form"),
    ]
    for moment, text, source in steps:
        with time_machine.travel(moment, tick=False):
            write_config(path, text, source)
    with app.app_context():
        for host in ("me@laptop.example", "backup@nas.example"):
            mark_connection_tested(host)
        mark_setup_complete()


# --- the app ------------------------------------------------------------------


def make_remote_store() -> None:
    """A look on the remote store finds what the local one has, and one snapshot more. The
    local one is there: it has its marker."""
    from backup_server import remote_snapshots
    from backup_server.store_marker import MARKER

    (STORE / MARKER).touch()

    snapshots, folder = remote_snapshots.snapshots, remote_snapshots.folder
    measure = remote_snapshots.measure

    def one_more(_store, *args):
        found = snapshots(str(STORE), *args)
        found.names = sorted([*found.names, "2027-02-08"], reverse=True)
        return found

    remote_snapshots.snapshots = one_more
    remote_snapshots.folder = lambda _store, *args: folder(str(STORE), *args)
    remote_snapshots.measure = lambda _store, *args, **more: measure(str(STORE), *args, **more)


def make_settings_copy() -> None:
    """A copy of the settings on the remote store, of the last night, and what the page finds in
    the environment."""
    from backup_server.export_file import Key
    from backup_server.settings_copy import Kept, _save
    from web.settings_copy import _ENVIRONMENT

    _save(DATA, Kept(Key(b"k" * 32, b"s" * 16), "homeserver", "4f1c",
                     made=(NOW.replace(hour=3, minute=41)).timestamp(),
                     store="backup@nas.example:/volume1/backups", size=1_240_000))
    for name in _ENVIRONMENT:
        os.environ.pop(name, None)
    os.environ.update({"SECRET_KEY": "demo", "ADMIN_PASSWORD": "demo", "TZ": ZONE,
                       "SMTP_HOST": "demo", "SMTP_USER": "demo", "SMTP_PASSWORD": "demo"})


def start_app() -> tuple[str, object]:
    """Start the web app on the demo data, in a thread; its address."""
    from werkzeug.serving import make_server

    from config.config import BaseConfig
    from web import scheduler
    from web.app import create_app

    class Demo(BaseConfig):
        APP_ENV = "production"
        TESTING = True   # no scheduler thread of its own: the jobs are registered below
        DATA_ROOT = DATA
        CONFIG_PATH = DATA / "backup_config.yml"
        DB_PATH = DATA / "log.db"
        SSH_KEY_DIR = DATA / "ssh"
        KNOWN_HOSTS_PATH = DATA / "ssh" / "known_hosts"
        SSH_CONFIG_PATH = DATA / "ssh" / "ssh_config"
        HELP_DIR = DATA / "help"
        ADMIN_USER, ADMIN_PASSWORD = LOGIN
        SECRET_KEY = "screenshots"
        SMTP_HOST = "smtp.example.com"
        SMTP_USER = "backups@example.com"
        SMTP_PASSWORD = "demo"
        GMAIL_PASSWORD = ""

    DATA.mkdir(parents=True, exist_ok=True)
    app = create_app(Demo())
    make_config(app)
    make_keys()
    make_sources()
    snapshots = make_snapshots()
    make_history(snapshots)
    make_remote_store()
    make_settings_copy()
    scheduler.refresh_jobs(app)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}", app


# --- the screens --------------------------------------------------------------


@dataclass
class Screen:
    """A screenshot: the page, what to do there first, and what to wait for."""

    name: str
    url: str
    wait: str | None = None
    prepare: Callable | None = None
    height: int = HEIGHT
    # False for a state that only the accessibility test looks at
    picture: bool = True
    # Puts the app in the state the screen shows, and returns what undoes it
    setup: Callable[[], Callable[[], None]] | None = field(default=None, repr=False)


def _chart(page) -> None:
    """The chart of the snapshots, opened, at the top of the window."""
    page.click("#snapshot-chart > summary")
    page.evaluate("document.getElementById('snapshot-chart').scrollIntoView()")
    page.mouse.move(0, 0)


def _keep_less(page) -> None:
    """The question before a save on the General page that keeps less."""
    page.evaluate("document.getElementById('more-settings').open = true")
    page.fill("#keep-monthly", "6")
    page.fill("#keep-weekly", "3")
    with page.expect_navigation():
        page.click("#general-form button.btn-primary")
    page.evaluate("document.getElementById('retention').scrollIntoView()")
    page.mouse.move(0, 0)


def _find(page) -> None:
    page.fill("#find-form input[name=q]", "garden")
    page.click("#find-start")


def _running_backup(app) -> Callable[[], None]:
    """A backup of all tasks, at the sync of the second, each step at its own
    time before ``NOW``; the undo ends it after the screenshot."""
    import time_machine

    from web.run_state import state

    progress = DATA / "sync-progress"

    def at(minutes: float):
        return time_machine.travel(NOW - timedelta(minutes=minutes), tick=False)

    def steps(task: str, index: int, begin: float, length: dict[str, float],
              lines: list[str]) -> float:
        with at(begin):
            state.task_started(task, index, len(TASKS))
            state.add_line(f"Task '{task}' starting ({index} of {len(TASKS)})")
        for step, minutes in length.items():
            with at(begin):
                state.step_running(step)
                for line in lines if step == "backup" else []:
                    state.add_line(line)
            begin -= minutes
            if begin <= 0:
                return begin
            with at(begin):
                state.step_done(step, True)
        return begin

    def start() -> None:
        with at(13):
            state.start("all", estimates={"documents": {"backup": 250, "sync": 180}},
                        progress_file=str(progress), tasks=list(TASKS))
        steps("photos", 1, 13, {"backup": 4.5, "retention": 0.1, "sync": 2.2, "space": 0.2}, [
            "Backup of me@laptop.example:/home/me/Pictures/ to /srv/backups/photos/2027-03-15",
            "receiving incremental file list",
            "2027/spring/",
            "2027/spring/blossom.jpg",
            "sent 1.86K bytes  received 2.10M bytes  total size 14.10M",
        ])
        with at(6):
            state.task_ended("photos", True)
        steps("documents", 2, 6, {"backup": 3.9, "retention": 0.1, "sync": 9}, [
            "Backup of /srv/documents/ to /srv/backups/documents/2027-03-15",
            "sending incremental file list",
            "letters/bank.odt",
            "taxes/2027/salary.pdf",
            "sent 1.13M bytes  received 2.41K bytes  total size 1.33M",
            "Retention: keeping 23 snapshots, removing 2027-02-07",
            "Sync to backup@nas.example:/volume1/backups/documents",
        ])
        progress.write_text("task=documents\nsnapshots_total=3\nsnapshots_done=1\n"
                            "snapshots_failed=0\nsnapshot=2027-03-14\nfiles=184\n"
                            "bytes=96468992\nspeed=4718592\nbwlimit=\n")
        return lambda: state.finish(True)

    return start


def _in_the_wizard() -> Callable[[], None]:
    """Setup not finished yet: the laptop's connection still to be tested."""
    path = DATA / "setup_state.json"
    finished = path.read_text()
    path.write_text(json.dumps({"tested_hosts": ["backup@nas.example"], "complete": False}))
    return lambda: path.write_text(finished)


def _a_new_machine() -> Callable[[], None]:
    """The laptop has a key, and neither a trusted host key nor a test yet."""
    path, known = DATA / "setup_state.json", DATA / "ssh" / "known_hosts"
    before, hosts = path.read_text(), known.read_text()
    path.write_text(json.dumps({"tested_hosts": ["backup@nas.example"], "complete": True}))
    known.write_text("".join(line for line in hosts.splitlines(keepends=True)
                             if not line.startswith("laptop")))

    def undo() -> None:
        path.write_text(before)
        known.write_text(hosts)

    return undo


def _new_server(config: str | None = None) -> Callable[[], None]:
    """Setup just started: no configuration yet, or this one."""
    in_the_wizard = _in_the_wizard()
    path = DATA / "backup_config.yml"
    before = path.read_text()
    if config is None:
        path.unlink()
    else:
        path.write_text(config)

    def undo() -> None:
        path.write_text(before)
        in_the_wizard()

    return undo


def _no_task_yet() -> Callable[[], None]:
    """The first step of the wizard is done."""
    from web import settings_form

    return _new_server(settings_form.apply_setup("", {
        "dir_backup_local": "/srv/backups",
        "dir_backup_remote": "backup@nas.example:/volume1/backups",
        "email_sender": "mnemosynce@example.com", "email_report": "you@example.com"}))


def _refused_store() -> Callable[[], None]:
    """The drive of the local store is not mounted."""
    from backup_server.database import LogDB

    with LogDB(str(DATA / "log.db")) as log_db:
        log_db.miss_store("/srv/backups")

    def undo() -> None:
        with LogDB(str(DATA / "log.db")) as log_db:
            log_db.mark_store("/srv/backups")

    return undo


def _no_settings_copy() -> Callable[[], None]:
    """Nobody chose a recovery password yet."""
    from backup_server import settings_copy

    path = DATA / settings_copy.FILE
    before, name = path.read_bytes(), settings_copy.server_name
    path.unlink()
    settings_copy.server_name = lambda: "homeserver"

    def undo() -> None:
        path.write_bytes(before)
        settings_copy.server_name = name

    return undo


def _failed_trial() -> Callable[[], None]:
    """A database did not come back well this month, and the copy of the settings not at all."""
    from backup_server.database import LogDB

    failed = {"success": False, "completed": True, "stopped": False, "nothing": False,
              "dt_end": NOW.timestamp()}
    with LogDB(str(DATA / "log.db")) as log_db:
        ids = [log_db.trials.start(task, NOW.timestamp()) for task in ("nextcloud", "")]
        log_db.trials.end(ids[0], {**failed, "faults": 1, "message":
                                   "Tried snapshot 2027-03-15: 1 database: 1 damaged"})
        log_db.trials.end(ids[1], {**failed, "completed": False, "faults": 0, "message":
                                   "ssh: connect to host nas.example port 22: No route to "
                                   "host"})

    def undo() -> None:
        with LogDB(str(DATA / "log.db")) as log_db, log_db.db:
            log_db.db.executemany("DELETE FROM trial_run WHERE id = ?", [(one,) for one in ids])

    return undo


def _missing_figure() -> Callable[[], None]:
    """The last count of nextcloud on the remote store missed what deleting would free."""
    from backup_server.database import LogDB

    last = ("WHERE id_task = 'nextcloud' AND dt_counted = "
            "(SELECT MAX(dt_counted) FROM remote_space_count WHERE id_task = 'nextcloud')")
    freed = ("UPDATE remote_snapshot_space SET freed = ? "
             "WHERE id_task = 'nextcloud' AND snapshot = ?")
    with LogDB(str(DATA / "log.db")) as log_db, log_db.db:
        before = log_db.db.execute("SELECT freed, snapshot FROM remote_snapshot_space "
                                   "WHERE id_task = 'nextcloud'").fetchall()
        log_db.db.execute(f"UPDATE remote_space_count SET errors = ? {last}", (json.dumps(
            ["Could not count what deleting a snapshot would free: find: not found"]),))
        log_db.db.executemany(freed, [(None, name) for _, name in before])

    def undo() -> None:
        with LogDB(str(DATA / "log.db")) as log_db, log_db.db:
            log_db.db.execute(f"UPDATE remote_space_count SET errors = '[]' {last}")
            log_db.db.executemany(freed, before)

    return undo


def _empty_source() -> Callable[[], None]:
    """The drive of the source of a task is not mounted."""
    import yaml

    from backup_server.database import LogDB

    config = yaml.safe_load((DATA / "backup_config.yml").read_text())
    task = next(t for t in config["tasks"] if t["name"] == "photos")
    with LogDB(str(DATA / "log.db")) as log_db:
        log_db.miss_source(task["name"], task["dir_source"])

    def undo() -> None:
        with LogDB(str(DATA / "log.db")) as log_db:
            log_db.source_backed_up(task["name"])

    return undo


def _databases_in_the_source() -> Callable[[], None]:
    """A look in the source of a task finds two databases, as over SSH with the use of Docker."""
    from backup_server.look import Look
    from backup_server.recognise import Container, Found
    from web import found_in_source

    look = found_in_source.look
    found_in_source.look = lambda task, *_args: Look([
        Found("sqlite", "digikam4.db"),
        Found("mariadb", "photoprism/database", Container(
            "photoprism-db", "mariadb:11", settings={"MARIADB_USER": "photoprism",
                                                     "MARIADB_DATABASE": "photoprism"})),
    ], docker="yes", root="/home/me/Pictures")

    def undo() -> None:
        found_in_source.look = look

    return undo


def _a_large_file_in_the_snapshots() -> Callable[[], None]:
    """The snapshots of a task keep the disk of a virtual machine again and again."""
    from backup_server.large_files import ChangingFile
    from backup_server.look import Look
    from web import found_in_source, large_in_source

    look, in_snapshots = found_in_source.look, found_in_source.in_snapshots
    found_in_source.look = lambda *_args: Look([])
    found_in_source.in_snapshots = lambda *_args: [large_in_source._changing(
        ChangingFile("vm/windows.qcow2", 60 * 10**9, 6, 7, 410 * 10**9))]

    def undo() -> None:
        found_in_source.look, found_in_source.in_snapshots = look, in_snapshots

    return undo


def _figures(log_db, total: tuple, snapshots: list[tuple]) -> None:
    """Put other figures in the last count of nextcloud: used, full copies and when, and of
    each snapshot what it added, what deleting it would free, its full copy and its name."""
    log_db.db.execute("UPDATE space_count SET used = ?, full_copies = ? "
                      "WHERE id_task = 'nextcloud' AND dt_counted = ?", total)
    log_db.db.executemany("UPDATE snapshot_space SET added = ?, freed = ?, full_copy = ? "
                          "WHERE id_task = 'nextcloud' AND snapshot = ?", snapshots)


def _large_files_on_the_space_page() -> Callable[[], None]:
    """The snapshots of nextcloud keep two such files: one to decide about, and one to keep."""
    from backup_server.database import LogDB
    from backup_server.large_files import ChangingFile
    from web import large_in_source

    files = [ChangingFile("data/me/files/Machines/windows.qcow2", 60 * 10**9, 6, 7, 410 * 10**9),
             ChangingFile("data/me/files/Mail/archive.pst", 8 * 10**9, 4, 7, 40 * 10**9)]
    asked, is_kept = large_in_source._asked, large_in_source.is_kept
    large_in_source._asked = lambda *_args: files[:1]
    large_in_source.is_kept = lambda path, _task: path == files[1].path
    with LogDB(str(DATA / "log.db")) as log_db, log_db.db:
        log_db.db.executemany(
            "INSERT INTO changing_file (id_task, path, size, changed, compared, copies) "
            "VALUES ('nextcloud', :path, :size, :changed, :compared, :copies)",
            [vars(one) for one in files])
        # The other figures of the page go with it: the newest 7 snapshots have both files
        total = log_db.db.execute("SELECT MAX(dt_counted), used, full_copies FROM space_count "
                                  "WHERE id_task = 'nextcloud'").fetchone()
        rows = log_db.db.execute(
            "SELECT added, freed, full_copy, snapshot FROM snapshot_space "
            "WHERE id_task = 'nextcloud' ORDER BY snapshot DESC LIMIT 7").fetchall()
        copies, size = sum(one.copies for one in files), sum(one.size for one in files)
        _figures(log_db, (total[1] + copies, total[2] + 7 * size, total[0]),
                 [(added + copies // 7, freed + copies // 7, full + size, name)
                  for added, freed, full, name in rows])

    def undo() -> None:
        large_in_source._asked, large_in_source.is_kept = asked, is_kept
        with LogDB(str(DATA / "log.db")) as log_db, log_db.db:
            log_db.db.execute("DELETE FROM changing_file WHERE id_task = 'nextcloud'")
            _figures(log_db, (total[1], total[2], total[0]), rows)

    return undo


def _databases_in_the_tasks() -> Callable[[], None]:
    """The same in the task of the laptop only; the others have none."""
    from backup_server.look import Look
    from web import found_in_source

    undo = _databases_in_the_source()
    databases = found_in_source.look
    found_in_source.look = lambda task, *args: databases(task, *args) \
        if "me@laptop" in task["dir_source"] else Look([])
    return undo


def _look_in_every_task(page) -> None:
    page.click("#look-start")
    page.wait_for_selector("#look-stop", state="hidden")
    page.mouse.move(0, 0)


def _databases_on_a_machine() -> Callable[[], None]:
    """In the setup wizard, with the laptop tested too: two databases in the source there."""
    path = DATA / "setup_state.json"
    in_the_wizard, databases = _in_the_wizard(), _databases_in_the_source()
    path.write_text(json.dumps({"tested_hosts": ["backup@nas.example", "me@laptop.example"],
                                "complete": False}))

    def undo() -> None:
        databases()
        in_the_wizard()

    return undo


def _the_copy(page) -> None:
    """The copy of the settings, at the top of the window."""
    page.evaluate("document.getElementById('copy').scrollIntoView()")


def _the_source(page) -> None:
    """The source and what was found in it, at the top of the window."""
    page.wait_for_selector("[data-found] li")
    page.evaluate("document.getElementById('source-local').closest('fieldset').scrollIntoView()")


def _the_test(page) -> None:
    """The test of a machine and what was found in its tasks, at the end of the window."""
    page.wait_for_selector("[data-tasks] a")
    page.evaluate("document.querySelector('[data-machine][open]').scrollIntoView({block: 'end'})")


def screens(app) -> list[Screen]:
    docs = sorted(p.name for p in (STORE / "documents").iterdir() if p.is_dir())
    from backup_server.database import LogDB

    with LogDB(str(DATA / "log.db")) as log_db:
        id_check = log_db.db.execute("SELECT MAX(id) FROM check_run").fetchone()[0]
        id_trial = log_db.db.execute("SELECT MIN(id) FROM trial_run").fetchone()[0]
    return [
        Screen("dashboard", "/dashboard/"),
        Screen("store-refused", "/dashboard/", setup=_refused_store, height=570),
        Screen("source-empty", "/dashboard/", setup=_empty_source, height=570),
        Screen("activity", "/activity/", setup=_running_backup(app),
               wait="#progress-card:visible"),
        Screen("history", "/activity/"),
        Screen("space", "/dashboard/space/nextcloud"),
        Screen("space-large", "/dashboard/space/nextcloud", setup=_large_files_on_the_space_page),
        Screen("space-remote", "/dashboard/space/nextcloud?store=remote", setup=_missing_figure),
        Screen("snapshots", "/snapshots/documents/"),
        Screen("find", "/snapshots/photos/", prepare=_find, wait="#found:not([hidden])",
               height=600),
        Screen("snapshots-remote", "/snapshots/documents/remote/", wait="#remote-list", height=640),
        # After the other pages with the chart: the browser remembers that it is open
        Screen("snapshot-chart", "/snapshots/documents/", prepare=_chart),
        Screen("changes", f"/snapshots/documents/compare?old={docs[-8]}&new={docs[-1]}",
               wait="#compare-result:not([hidden])"),
        Screen("restore", f"/snapshots/documents/{docs[-2]}/restore?path=taxes/2026"),
        Screen("restore-remote", f"/snapshots/documents/remote/{docs[-2]}/restore?path=taxes/2026",
               wait="#restore-plan"),
        Screen("pin", f"/snapshots/documents/{docs[-6]}/pin"),
        Screen("check", f"/snapshots/nextcloud/checks/{id_check}"),
        Screen("trial", f"/trials/{id_trial}", height=620),
        Screen("trial-failed", "/dashboard/", setup=_failed_trial, picture=False),
        Screen("editor", "/config/"),
        Screen("general", "/general/"),
        Screen("keep-less", "/general/", prepare=_keep_less, wait="#removed-snapshots li"),
        Screen("task-form", "/tasks/nextcloud/edit", wait="[data-look-again]:visible"),
        Screen("task-found", "/tasks/photos/edit", setup=_databases_in_the_source,
               wait="[data-found] li:visible", prepare=_the_source, height=760),
        Screen("task-large", "/tasks/documents/edit", setup=_a_large_file_in_the_snapshots,
               wait="[data-look-again]:visible", prepare=_the_source, height=760),
        Screen("tasks-found", "/tasks/", setup=_databases_in_the_tasks,
               prepare=_look_in_every_task, wait="#look-list li:visible", height=880),
        Screen("config-history", "/config/history/"),
        Screen("schedule", "/schedule/"),
        Screen("machines", "/machines/", setup=_a_new_machine),
        Screen("transfer", "/transfer/"),
        Screen("copy", "/transfer/", prepare=_the_copy),
        Screen("copy-choose", "/transfer/", setup=_no_settings_copy, picture=False),
        Screen("copy-none", "/dashboard/", setup=_no_settings_copy, picture=False),
        Screen("wizard-stores", "/setup/stores", setup=_new_server),
        Screen("wizard-task", "/setup/tasks", setup=_no_task_yet),
        Screen("wizard-tasks", "/setup/tasks", setup=_in_the_wizard),
        Screen("wizard-config", "/setup/config", setup=_no_task_yet),
        Screen("wizard-machines", "/setup/machines", setup=_in_the_wizard),
        Screen("wizard-found", "/setup/machines", setup=_databases_on_a_machine,
               wait="[data-tasks] a:visible", prepare=_the_test),
        Screen("wizard-schedule", "/setup/schedule", setup=_in_the_wizard),
    ]


# --- taking them --------------------------------------------------------------


def _to_webp(png: bytes) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(out, "WEBP", quality=QUALITY, method=6)
    return out.getvalue()


def _same(webp: bytes, path: Path) -> bool:
    """Whether *webp* shows what the screenshot at *path* shows. Chromium
    draws text a shade differently from run to run, so a screenshot is the
    same while fewer than ``SAME_PIXELS`` pixels differ clearly; a changed
    word differs in hundreds."""
    from PIL import Image, ImageChops

    if not path.exists():
        return False
    new, old = (Image.open(f).convert("L") for f in (io.BytesIO(webp), path))
    if new.size != old.size:
        return False
    diff = ImageChops.difference(new, old).point(lambda v: 255 if v > 24 else 0)
    return diff.histogram()[255] < SAME_PIXELS


def shoot(base: str, app, only: set[str] | None) -> dict[str, int]:
    from playwright.sync_api import sync_playwright


    sizes: dict[str, int] = {}
    todo = [s for s in screens(app) if s.picture and (not only or s.name in only)]
    if only and len(todo) != len(only):
        raise SystemExit(f"No such screen: {', '.join(sorted(only - {s.name for s in todo}))}")
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for theme in ("light", "dark"):
            context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT},
                                          color_scheme=theme, timezone_id=ZONE,
                                          locale="en-GB", device_scale_factor=1)
            context.add_init_script("localStorage.removeItem('bs-theme')")
            page = context.new_page()
            page.clock.install(time=NOW)
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(f"{base}/login")
            page.fill("input[name=username]", LOGIN[0])
            page.fill("input[name=password]", LOGIN[1])
            page.click("main button[type=submit]")
            page.wait_for_load_state("networkidle")
            for screen in todo:
                undo = screen.setup() if screen.setup else None
                try:
                    response = page.goto(base + screen.url)
                    if response is None or response.status != 200:
                        raise SystemExit(f"{screen.name}: {screen.url} answered "
                                         f"{response.status if response else 'nothing'}")
                    page.add_style_tag(content="*{transition:none!important;"
                                               "animation:none!important;caret-color:transparent}")
                    if screen.prepare:
                        screen.prepare(page)
                    if screen.wait:
                        page.wait_for_selector(screen.wait, timeout=15_000)
                    page.wait_for_load_state("networkidle")
                    page.clock.run_for(1000)
                    page.wait_for_timeout(300)
                    if errors:
                        raise SystemExit(f"{screen.name}: a script error: {errors[0]}")
                    png = page.screenshot(clip={"x": 0, "y": 0, "width": WIDTH,
                                                "height": screen.height})
                finally:
                    if undo:
                        undo()
                webp = _to_webp(png)
                path = OUT / f"{screen.name}-{theme}.webp"
                if _same(webp, path):
                    webp = path.read_bytes()   # kept as it was, so git sees no change
                else:
                    path.write_bytes(webp)
                sizes[f"{screen.name}-{theme}"] = len(webp)
            context.close()
        browser.close()
    return sizes


def inside(only: set[str] | None) -> None:
    import time_machine

    os.environ["TZ"] = ZONE
    sys.path.insert(0, str(REPO / "src"))
    logging.disable(logging.WARNING)
    with time_machine.travel(NOW, tick=False):
        base, app = start_app()
        sizes = shoot(base, app, only)
    total = sum(p.stat().st_size for p in OUT.glob("*.webp"))
    for name, size in sorted(sizes.items()):
        print(f"{name:28} {size // 1024:5} KB")
    print(f"{'all screenshots':28} {total // 1024:5} KB (at most {MAX_TOTAL // 1024} KB)")
    if total > MAX_TOTAL:
        raise SystemExit("The screenshots are larger than MAX_TOTAL together.")


def serve() -> None:
    """Keep the demo app running for another program, such as the accessibility
    test. The first line on stdout is JSON: its address, the login, the time and
    the pages by name. A line with a page's name on stdin then puts the app in
    the state that page shows, and an empty line undoes it; each is answered
    with ``ok``. It ends when stdin does."""
    import time_machine

    os.environ["TZ"] = ZONE
    sys.path.insert(0, str(REPO / "src"))
    logging.disable(logging.WARNING)
    from web import transfer

    # The clock stands still in 2027, a file gets the real time: it is not too old
    transfer._PENDING_MAX_AGE = float("inf")
    with time_machine.travel(NOW, tick=False):
        base, app = start_app()
        setups = {s.name: s.setup for s in screens(app)}
        print(json.dumps({"base": base, "login": LOGIN, "now": NOW.isoformat(), "zone": ZONE,
                          "pages": {s.name: s.url for s in screens(app)}}), flush=True)
        undo = None
        for line in sys.stdin:
            if undo:
                undo()
            setup = setups[line.strip()] if line.strip() else None
            undo = setup() if setup else None
            print("ok", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", action="append", help="only this screen (repeatable)")
    parser.add_argument("--serve", action="store_true",
                        help="keep the demo app running instead, for the accessibility test")
    args = parser.parse_args()
    if os.environ.get(INSIDE):
        if args.serve:
            serve()
        else:
            inside(set(args.only) if args.only else None)
        return
    if not shutil.which("unshare"):
        raise SystemExit("This script needs unshare (util-linux), for a /srv of its own.")
    # A mount namespace of its own, as root in a user namespace, with an empty /srv
    command = ["unshare", "--user", "--map-root-user", "--mount", "sh", "-c",
               'mount -t tmpfs none /srv && exec "$0" "$@"', sys.executable, __file__,
               *(["--serve"] if args.serve else []),
               *sum((["--only", o] for o in args.only or []), [])]
    sys.exit(subprocess.run(command, env={**os.environ, INSIDE: "1"}).returncode)


if __name__ == "__main__":
    main()
