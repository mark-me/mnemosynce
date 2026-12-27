"""Snapshot routes: pick a task and a snapshot, walk its folders, download.

GET /snapshots/                                — the tasks, with their snapshots
GET /snapshots/<task>/                         — a task's snapshots, newest first
GET /snapshots/<task>/<snapshot>/?path=<path>  — a folder of a snapshot
GET /snapshots/<task>/<snapshot>/download?path=<path> — a file, or a folder as zip
GET /snapshots/<task>/find?q=<name>            — files whose name holds <name>, in
                                                 every snapshot, as NDJSON while found
GET /snapshots/<task>/compare?old=&new=&path=  — what changed between two snapshots
GET /snapshots/<task>/compare/changes?...      — the same, as NDJSON while compared
GET /snapshots/<task>/<snapshot>/restore?path= — what a restore of <path> does
POST /snapshots/<task>/<snapshot>/restore      — start it (``backup_server.restore``)
POST /snapshots/<task>/<snapshot>/check        — check it against the remote store or
                                                 the source (``backup_server.check``)
GET  /snapshots/<task>/checks/<id>             — a check, with its differences

The snapshots are only read; see ``web.snapshot_browser`` for what keeps a
path in its snapshot. A restore writes to the task's source, never to the
store. Only the tasks in the configuration can be browsed, in its local store.
"""

import json
import logging
import mimetypes
import os
import threading
from datetime import date
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    stream_with_context,
    url_for,
)
from markupsafe import escape
from werkzeug.datastructures import Headers

from backup_server import check as checking
from backup_server import pins
from backup_server import restore as restoring
from backup_server.backup_task import hold_task_lock
from backup_server.database import LogDB
from backup_server.retention import policy_of, retention
from web import runs, snapshot_chart, snapshot_compare
from web import snapshot_browser as browser
from web.auth import login_required
from web.clock import show_unix
from web.config_file import read_config, task_named
from web.dashboard_data import format_bytes
from web.i18n import _
from web.setup_guard import setup_complete_required

logger = logging.getLogger(__name__)
bp = Blueprint("snapshots", __name__, url_prefix="/snapshots")


def _tasks() -> tuple[Path | None, list[str]]:
    """The local store and the names of the tasks in the configuration."""
    config = read_config(current_app)
    store = config.get("dir_backup_local")
    names = [t["name"] for t in config.get("tasks") or []
             if isinstance(t, dict) and isinstance(t.get("name"), str)]
    return (Path(store) if isinstance(store, str) and store else None), names


def _task_dir(task: str) -> Path:
    """The folder of a configured task in the local store; 404 for another."""
    store, names = _tasks()
    if store is None or task not in names:
        abort(404)
    # The name as the configuration has it, not as asked for
    return store / names[names.index(task)]


def _spaces(task: str) -> dict[str, dict]:
    """Per snapshot its space as last counted: ``added``, ``freed`` and
    ``full_copy`` (see ``backup_server.space``)."""
    db = Path(current_app.config["DB_PATH"])
    if not db.exists():
        return {}
    with LogDB(str(db)) as log_db:
        return {s["snapshot"]: s for s in log_db.snapshot_space(task)}


@bp.route("/")
@login_required
@setup_complete_required
def index():
    """The tasks of the configuration, each with its snapshots."""
    store, names = _tasks()
    tasks = []
    for name in names:
        found = browser.snapshots(store / name) if store else []
        tasks.append({"name": name, "count": len(found), "newest": found[0] if found else None})
    return render_template("web/snapshots.html", tasks=tasks, store=store)


@bp.route("/<task>/")
@login_required
@setup_complete_required
def task(task: str):
    """A task's snapshots, newest first, with what each added where it is
    known, also as a chart, until when the retention keeps it, and how its
    last check ended."""
    task_dir = _task_dir(task)
    found = browser.snapshots(task_dir)
    spaces = _spaces(task_dir.name)
    added = {n: s["added"] for n, s in spaces.items() if s["added"] is not None}
    checked = _last_checks(task_dir.name)
    config = read_config(current_app)
    policy = policy_of(config, task_named(config, task_dir.name))
    remote = config.get("dir_backup_remote")
    sent = checking.synced(task_dir, remote, task_dir.name) if isinstance(remote, str) else set()
    kept = retention(found, policy)
    problem = None
    try:
        pinned = pins.read(task_dir)
    except pins.PinsError as exc:
        pinned, problem = {}, str(exc)
    rows = [{"name": n, "added": format_bytes(added[n]) if n in added else "",
             "kept": kept.get(n), "check": checked.get(n), "sent": n in sent,
             "pin": pinned.get(n)} for n in found]
    return render_template("web/snapshot_list.html", task=task, snapshots=rows,
                           chart=snapshot_chart.chart(found, spaces, kept, pinned),
                           policy=policy, pins_problem=problem, running=runs.is_run_active())


def _last_checks(task: str) -> dict[str, dict]:
    """Per snapshot its latest check that ended (``LogDB.last_checks``)."""
    db = Path(current_app.config["DB_PATH"])
    if not db.exists():
        return {}
    with LogDB(str(db)) as log_db:
        return log_db.last_checks(task)


def _place(task: str, snapshot: str, path: str):
    try:
        return browser.resolve(_task_dir(task), snapshot, path)
    except browser.NotInSnapshot:
        abort(404)


@bp.route("/<task>/<snapshot>/")
@login_required
@setup_complete_required
def browse(task: str, snapshot: str):
    """A folder of a snapshot: its folders, files and links."""
    path = request.args.get("path", "").strip("/")
    place, st = _place(task, snapshot, path)
    if browser.kind_of(st) != "dir":
        abort(404)
    try:
        entries, total = browser.list_folder(place)
    except OSError:
        abort(403)
    rows = [{
        "name": e.name, "kind": e.kind, "readable": e.readable, "target": e.target,
        "path": f"{path}/{e.name}" if path else e.name,
        "size": format_bytes(e.size) if e.size is not None else "",
        "mtime": show_unix(e.mtime),
    } for e in entries]
    names = path.split("/") if path else []
    crumbs = [{"name": n, "path": "/".join(names[:i + 1])} for i, n in enumerate(names)]
    return render_template("web/snapshot_browse.html", task=task, snapshot=snapshot,
                           path=path, crumbs=crumbs, entries=rows, total=total,
                           shown=len(rows), snapshots=browser.snapshots(_task_dir(task)))


@bp.route("/<task>/<snapshot>/download")
@login_required
@setup_complete_required
def download(task: str, snapshot: str):
    """A file as it is, or a folder, the whole snapshot included, as a zip."""
    path = request.args.get("path", "").strip("/")
    place, st = _place(task, snapshot, path)
    kind = browser.kind_of(st)
    if kind == "file":
        try:
            src = browser.open_file(place)
        except (OSError, browser.NotInSnapshot):
            abort(403)
        mimetype = mimetypes.guess_type(place.name)[0] or "application/octet-stream"
        return send_file(src, mimetype=mimetype, as_attachment=True,
                         download_name=place.name, last_modified=st.st_mtime)
    if kind != "dir":
        abort(404)
    if not browser.try_archive():
        return Response(
            _("%(count)s folders are being downloaded already; try again when one has finished.",
              count=browser.MAX_ARCHIVES) + "\n",
            status=429, mimetype="text/plain", headers={"Retry-After": "60"},
        )
    root = place.name if path else f"{task}-{snapshot}"
    headers = Headers()
    headers.add("Content-Disposition", "attachment", filename=f"{root}.zip")
    response = Response(stream_with_context(browser.zip_stream(place, root)),
                        mimetype="application/zip", headers=headers)
    # Also when the download is broken off, or never starts
    response.call_on_close(browser.release_archive)
    return response


@bp.route("/<task>/find")
@login_required
@setup_complete_required
def find(task: str):
    """Find files by name in all snapshots of a task: NDJSON, a line per event
    of ``snapshot_browser.find_files``, sent as it walks, each version of a
    file with the addresses of its folder and of its download in the last
    snapshot that holds it. Stops when the page stops reading."""
    task_dir = _task_dir(task)
    query = request.args.get("q", "").strip()
    if not query or len(query) > browser.MAX_QUERY or "/" in query:
        return Response(_("Give part of a file name, at most %(count)s characters, "
                          "without a slash.", count=browser.MAX_QUERY) + "\n",
                        status=400, mimetype="text/plain")
    if not browser.try_search():
        return Response(_("Another search is running; try again when it has finished.") + "\n",
                        status=429, mimetype="text/plain", headers={"Retry-After": "30"})

    def lines():
        for event in browser.find_files(task_dir, query):
            if event["type"] == "file":
                folder = event["path"].rpartition("/")[0]
                for v in event["versions"]:
                    v["size_text"] = format_bytes(v["size"])
                    v["mtime_text"] = show_unix(v.pop("mtime"))
                    v["browse"] = url_for("snapshots.browse", task=task, snapshot=v["last"],
                                          path=folder or None)
                    v["download"] = url_for("snapshots.download", task=task,
                                            snapshot=v["last"], path=event["path"])
            yield json.dumps(event) + "\n"

    response = Response(stream_with_context(lines()), mimetype="application/x-ndjson",
                        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    response.call_on_close(browser.release_search)
    return response


def _pair(task: str) -> tuple[Path, str, str, str]:
    """The task folder, the two snapshots of the request, older first, and
    the folder to compare; 404 when a snapshot is not the task's."""
    task_dir = _task_dir(task)
    found = browser.snapshots(task_dir)
    old, new = request.args.get("old", ""), request.args.get("new", "")
    if old not in found or new not in found:
        abort(404)
    old, new = sorted((found[found.index(old)], found[found.index(new)]))
    return task_dir, old, new, request.args.get("path", "").strip("/")


def _folder_in(task_dir: Path, snapshot: str, path: str) -> Path | None:
    """The folder *path* in *snapshot*, or None when it has none there."""
    try:
        place, st = browser.resolve(task_dir, snapshot, path)
    except browser.NotInSnapshot:
        return None
    return place if browser.kind_of(st) == "dir" else None


@bp.route("/<task>/compare")
@login_required
@setup_complete_required
def compare(task: str):
    """What changed between two snapshots, in the whole snapshot or a folder
    of it; the page asks for the changes, which take a while to find."""
    task_dir, old, new, path = _pair(task)
    if path and not (_folder_in(task_dir, old, path) or _folder_in(task_dir, new, path)):
        abort(404)
    if (request.args.get("old"), request.args.get("new")) != (old, new):
        return redirect(url_for("snapshots.compare", task=task, old=old, new=new,
                                path=path or None))
    names = path.split("/") if path else []
    crumbs = [{"name": n, "path": "/".join(names[:i + 1])} for i, n in enumerate(names)]
    return render_template("web/snapshot_compare.html", task=task, old=old, new=new,
                           path=path, crumbs=crumbs, snapshots=browser.snapshots(task_dir))


@bp.route("/<task>/compare/changes")
@login_required
@setup_complete_required
def compare_changes(task: str):
    """The changes between two snapshots as NDJSON: progress now and then
    while both are walked, then the result (``snapshot_compare.compare``).
    Stops when the page stops reading."""
    task_dir, old, new, path = _pair(task)
    old_dir, new_dir = _folder_in(task_dir, old, path), _folder_in(task_dir, new, path)
    if old_dir is None and new_dir is None:
        abort(404)
    if not browser.try_search():
        return Response(_("Another search or comparison is running; try again when it has "
                          "finished.") + "\n", status=429, mimetype="text/plain",
                        headers={"Retry-After": "30"})

    def lines():
        for event in snapshot_compare.compare(old_dir, new_dir, path):
            if event["type"] == "done":
                for group in event["groups"].values():
                    for f in group["files"]:
                        f["size_text"] = format_bytes(f["size"])
                        if "old_size" in f:
                            f["old_size_text"] = format_bytes(f["old_size"])
                    group["size_text"] = format_bytes(group["size"])
                for folder in event["folders"]:
                    folder["size_text"] = format_bytes(folder["size"])
            yield json.dumps(event) + "\n"

    response = Response(stream_with_context(lines()), mimetype="application/x-ndjson",
                        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    response.call_on_close(browser.release_search)
    return response


def _task_config(task: str) -> dict:
    """The task's section of the configuration; 404 when it has no dir_source."""
    found = task_named(read_config(current_app), task)
    if not found or not isinstance(found.get("dir_source"), str) or not found["dir_source"]:
        abort(404)
    return found


@bp.route("/<task>/<snapshot>/check", methods=["POST"])
@login_required
@setup_complete_required
def check_start(task: str, snapshot: str):
    """Check a snapshot against the remote store or the source, in the
    background, and show its progress."""
    task_dir = _task_dir(task)
    if snapshot not in browser.snapshots(task_dir):
        abort(404)
    against = request.form.get("against", "")
    back = url_for("snapshots.task", task=task_dir.name)
    if against not in checking.AGAINST:
        flash(_("Choose what to check the snapshot against."), "warning")
        return redirect(back)
    remote = read_config(current_app).get("dir_backup_remote")
    if not isinstance(remote, str) or not remote:
        abort(404)
    ssh_config = Path(current_app.config["SSH_CONFIG_PATH"])
    check = checking.Check(
        task=task_dir.name, snapshot=snapshot, against=against, task_dir=task_dir,
        dir_source=_task_config(task_dir.name)["dir_source"], dir_remote=remote,
        ssh_config_file=ssh_config if ssh_config.is_file() else None,
    )
    if not runs.try_reserve_run():
        flash(_("A backup, a restore or a check is running; try again when it has finished."),
              "warning")
        return redirect(back)
    app = current_app._get_current_object()
    try:
        threading.Thread(target=runs.run_checks, args=(app, [check]),
                         daemon=True, name="check").start()
    except Exception:
        runs.release_run()
        raise
    return redirect(url_for("activity.index"))


@bp.route("/<task>/checks/<int:id_check>")
@login_required
@setup_complete_required
def check_result(task: str, id_check: int):
    """A check of a snapshot: what it read, what it found, and each
    difference by path."""
    task_dir = _task_dir(task)
    db = Path(current_app.config["DB_PATH"])
    if not db.exists():
        abort(404)
    with LogDB(str(db)) as log_db:
        found = log_db.check(id_check)
    if found is None or found["task"] != task_dir.name:
        abort(404)
    faults = checking.FAULTS[found["against"]]
    return render_template(
        "web/snapshot_check.html", task=task_dir.name, check=found, faults=faults,
        started=show_unix(found["dt_start"]),
        size=format_bytes(found["bytes"]),
        exists=found["snapshot"] in browser.snapshots(task_dir),
    )


# ----------------------------------------------------------------------------
# Pinning a snapshot
# ----------------------------------------------------------------------------

def _snapshot(task_dir: Path, snapshot: str) -> str:
    """The name of a snapshot that is there; 404 for another."""
    names = browser.snapshots(task_dir)
    if snapshot not in names:
        abort(404)
    # The name as the folder has it, not as asked for
    return names[names.index(snapshot)]


@bp.route("/<task>/<snapshot>/pin")
@login_required
@setup_complete_required
def pin(task: str, snapshot: str):
    """What pinning the snapshot means, with its note; of a pinned one also what unpinning it
    does."""
    task_dir = _task_dir(task)
    name = _snapshot(task_dir, snapshot)
    try:
        note = pins.read(task_dir).get(name)
    except pins.PinsError:
        return redirect(url_for("snapshots.task", task=task_dir.name))   # says why
    config = read_config(current_app)
    policy = policy_of(config, task_named(config, task_dir.name))
    kept = retention(browser.snapshots(task_dir), policy)[name]
    return render_template("web/snapshot_pin.html", task=task_dir.name,
                           snapshot=name, note=note, until=kept["until"],
                           today=name == date.today().isoformat(),
                           longest=pins.LONGEST_NOTE)


def _change_pin(task: str, snapshot: str, note: str | None, done: str):
    """Pin the snapshot with *note*, or unpin it with None. Not while a run of the task goes on:
    it may be at its retention, or about to replace the snapshot of today."""
    task_dir = _task_dir(task)
    name = _snapshot(task_dir, snapshot)
    try:
        with hold_task_lock(task_dir) as locked:
            if not locked:
                flash(_("A backup, a restore or a check of this task is running; try again when "
                        "it has finished."), "warning")
                return redirect(url_for("snapshots.pin", task=task_dir.name, snapshot=name))
            _snapshot(task_dir, name)          # a run that just ended may have removed it
            pinned = pins.read(task_dir)
            pinned.pop(name, None)
            if note is not None:
                pinned[name] = pins.note_of(note)
            pins.write(task_dir, pinned)
            flash(done, "success")
    except pins.PinsError:
        pass                                   # the page with the snapshots says why
    except OSError:
        logger.exception("Cannot write the pins of %s", task_dir)
        flash(_("The pin could not be saved: Mnemosynce may not write in %(folder)s.",
                folder=escape(task_dir)), "danger")
    return redirect(url_for("snapshots.task", task=task_dir.name))


@bp.route("/<task>/<snapshot>/pin", methods=["POST"])
@login_required
@setup_complete_required
def save_pin(task: str, snapshot: str):
    """Pin the snapshot, or change its note."""
    return _change_pin(task, snapshot, request.form.get("note", ""),
                       _("Snapshot %(name)s is pinned.", name=escape(snapshot)))


@bp.route("/<task>/<snapshot>/unpin", methods=["POST"])
@login_required
@setup_complete_required
def unpin(task: str, snapshot: str):
    """Let the snapshot go: the retention decides about it again."""
    return _change_pin(task, snapshot, None,
                       _("Snapshot %(name)s is no longer pinned.", name=escape(snapshot)))


# How long the restore page counts the files it would put back; past it, it
# says "at least"
COUNT_BUDGET = 3.0


def _restore_of(task: str, snapshot: str, path: str) -> tuple[restoring.Restore, Path]:
    """The restore of *path* of a snapshot to the task's source, and the task's
    folder; 404 for the snapshot itself, a path that is not there, or one
    that is not a file or folder Mnemosynce may read."""
    if not path:
        abort(404)
    task_dir = _task_dir(task)
    place, st = _place(task, snapshot, path)
    if browser.kind_of(st) not in ("file", "dir") or not os.access(place, os.R_OK):
        abort(404)
    config = read_config(current_app)
    source = (task_named(config, task) or {}).get("dir_source")
    if not isinstance(source, str) or not source:
        abort(404)
    # The SSH settings of the backups (see main), where there are any
    ssh_config = Path(current_app.config["SSH_CONFIG_PATH"])
    # The names as the store has them, not as asked for
    snapshot_name, *names = place.relative_to(task_dir).parts
    restore = restoring.Restore(
        task=task_dir.name, snapshot=snapshot_name, path="/".join(names),
        place=place, dir_source=source,
        ssh_config_file=ssh_config if ssh_config.is_file() else None,
    )
    return restore, task_dir


@bp.route("/<task>/<snapshot>/restore")
@login_required
@setup_complete_required
def restore(task: str, snapshot: str):
    """What a restore of a file or folder does, before it starts: from where,
    to where, how many files and how large, and the choice what to do with
    the current version."""
    path = request.args.get("path", "").strip("/")
    plan = _restore_of(task, snapshot, path)[0]
    counted = restoring.count(plan.place, COUNT_BUDGET)
    names = path.split("/")
    crumbs = [{"name": n, "path": "/".join(names[:i + 1])} for i, n in enumerate(names)]
    return render_template(
        "web/snapshot_restore.html", task=task, snapshot=snapshot, path=path, crumbs=crumbs,
        is_dir=plan.is_dir, target=plan.target, where=plan.where, login=plan.login,
        files=counted.files, size=format_bytes(counted.size), complete=counted.complete,
        aside=restoring.aside_name(plan.target, plan.now()).rsplit("/", 1)[-1],
        running=runs.is_run_active(),
    )


@bp.route("/<task>/<snapshot>/restore", methods=["POST"])
@login_required
@setup_complete_required
def restore_start(task: str, snapshot: str):
    """Start a restore in the background, and show its progress."""
    path = request.form.get("path", "").strip("/")
    mode = request.form.get("mode", "")
    plan, task_dir = _restore_of(task, snapshot, path)
    back = url_for("snapshots.restore", task=plan.task, snapshot=plan.snapshot, path=path)
    if mode not in restoring.MODES:
        flash(_("Choose what happens to the current version."), "warning")
        return redirect(back)
    plan.keep = mode == restoring.KEEP
    if not runs.try_reserve_run():
        flash(_("A backup or a restore is running; try again when it has finished."), "warning")
        return redirect(back)
    app = current_app._get_current_object()
    try:
        threading.Thread(target=runs.run_restore, args=(app, plan, task_dir),
                         daemon=True, name="restore").start()
    except Exception:
        runs.release_run()
        raise
    return redirect(url_for("activity.index"))
