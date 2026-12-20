"""Snapshot routes: pick a task and a snapshot, walk its folders, download.

GET /snapshots/                                — the tasks, with their snapshots
GET /snapshots/<task>/                         — a task's snapshots, newest first
GET /snapshots/<task>/<snapshot>/?path=<path>  — a folder of a snapshot
GET /snapshots/<task>/<snapshot>/download?path=<path> — a file, or a folder as zip

Read only; see ``web.snapshot_browser`` for what keeps a path in its snapshot.
Only the tasks in the configuration can be browsed, in its local store.
"""

import mimetypes
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    render_template,
    request,
    send_file,
    stream_with_context,
)
from werkzeug.datastructures import Headers

from backup_server.database import LogDB
from web import snapshot_browser as browser
from web.auth import login_required
from web.clock import show_unix
from web.dashboard_data import format_bytes
from web.mail import read_config
from web.setup_guard import setup_complete_required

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


def _added(task: str) -> dict[str, int]:
    """Per snapshot what it added, as last counted (see ``backup_server.space``)."""
    db = Path(current_app.config["DB_PATH"])
    if not db.exists():
        return {}
    with LogDB(str(db)) as log_db:
        return {s["snapshot"]: s["added"] for s in log_db.snapshot_space(task)
                if s["added"] is not None}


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
    """A task's snapshots, newest first, with what each added where it is known."""
    found = browser.snapshots(_task_dir(task))
    added = _added(task)
    rows = [{"name": n, "added": format_bytes(added[n]) if n in added else ""} for n in found]
    return render_template("web/snapshot_list.html", task=task, snapshots=rows)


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
            f"{browser.MAX_ARCHIVES} folders are being downloaded already; "
            "try again when one has finished.\n",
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
