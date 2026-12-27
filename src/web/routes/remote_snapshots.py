"""The snapshots of a task on the remote store, and their folders.

GET /snapshots/<task>/remote/                        — the snapshots there
GET /snapshots/<task>/remote/<snapshot>/?path=<path> — a folder of one
GET /snapshots/<task>/remote/<snapshot>/restore?path=<path> — what a restore of it does
POST /snapshots/<task>/remote/<snapshot>/restore     — start it
GET /snapshots/<task>/remote/<snapshot>/download?path=<path> — a file, or a folder as zip

The first three give a page without what is on the remote store, so it opens at once, also when the
other machine is off. Its script (``static/js/remote_snapshots.js``) asks the same address with
``look=<a name for the open page>`` for that part; when it cannot be had, the answer is the reason
as text. A download that cannot start leads back to the folder, which says why. Only the
restore writes, at the source; ``web.remote_browser`` does the looking.
"""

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
    stream_with_context,
    url_for,
)
from markupsafe import escape

from backup_server.remote_restore import RemoteRestore, fetch_in, room_free, room_needed
from backup_server.restore import Count, aside_name
from backup_server.retention import SNAPSHOT_RE
from backup_server.snapshot_entries import NotInSnapshot, split_path
from web import remote_browser, restore_start, runs
from web import snapshot_browser as browser
from web.auth import login_required
from web.config_file import read_config, task_named
from web.dashboard_data import format_bytes
from web.setup_guard import setup_complete_required
from web.snapshot_folder import as_page, download_headers
from web.snapshot_stores import is_gone, local_store, remote_store, ssh_config, task_names

bp = Blueprint("remote_snapshots", __name__, url_prefix="/snapshots/<task>/remote")


def _task(task: str) -> str:
    """The name of a task as the configuration has it; 404 for another."""
    names = task_names()
    if task not in names or not remote_store():
        abort(404)
    return names[names.index(task)]


def _part(template: str, **values) -> Response:
    return Response(render_template(template, **values), headers={"Cache-Control": "no-store"})


@bp.errorhandler(remote_browser.NoLook)
def _no_look(exc: remote_browser.NoLook) -> Response:
    return Response(str(exc), status=exc.status, mimetype="text/plain",
                    headers={"Cache-Control": "no-store"})


@bp.route("/")
@login_required
@setup_complete_required
def task(task: str):
    """The snapshots of the task there, newest first, with which of them are pinned and which
    the local store does not have."""
    name = _task(task)
    if page := request.args.get("look"):
        found = remote_browser.snapshots(name, page)
        store = local_store()
        # Without the local store nothing can be said of what only the other one has
        here = None if store is None or is_gone(store) else browser.snapshots(store / name)
        return _part("web/_remote_snapshots.html", task=name, snapshots=[
            {"name": one, "pin": found.pins.get(one), "only": here is not None and one not in here}
            for one in found.names])
    return render_template("web/snapshot_remote.html", task=name, store=remote_store())


def _place(task: str, snapshot: str) -> tuple[str, str]:
    """The task, and the path in the snapshot that is asked for; 404 when they cannot be."""
    path = request.values.get("path", "").strip("/")
    try:
        split_path(path)
    except NotInSnapshot:
        abort(404)
    if not SNAPSHOT_RE.fullmatch(snapshot):
        abort(404)
    return _task(task), path


@bp.route("/<snapshot>/")
@login_required
@setup_complete_required
def browse(task: str, snapshot: str):
    """A folder of a snapshot there: its folders, files and links."""
    name, path = _place(task, snapshot)
    if page := request.args.get("look"):
        entries, total = remote_browser.folder(name, snapshot, path, page)
        return _part("web/_remote_folder.html", task=name, snapshot=snapshot,
                     **as_page(entries, total, path, lambda inside: url_for(
                         "remote_snapshots.browse", task=name, snapshot=snapshot, path=inside)))
    return render_template("web/snapshot_remote.html", task=name, store=remote_store())


def _restore_of(task: str, snapshot: str) -> RemoteRestore:
    """The restore of the path that is asked for; 404 for the snapshot itself, and for a task
    without a source."""
    name, path = _place(task, snapshot)
    source = (task_named(read_config(current_app), name) or {}).get("dir_source")
    if not path or not isinstance(source, str) or not source:
        abort(404)
    store = local_store()
    here = None if store is None or is_gone(store) else store
    return RemoteRestore(
        remote_store(), fetch_in(here, name, Path(current_app.config["DB_PATH"]).parent),
        task=name, snapshot=snapshot, path=path, dir_source=source, ssh_config_file=ssh_config())


def _room(plan: RemoteRestore, total: Count) -> dict | None:
    """The room that fetching takes and that there is; None when nothing is fetched."""
    if not plan.fetches:
        return None
    needed, free = room_needed(total), room_free(plan.folder)
    return {"needed": format_bytes(needed) if total.complete else None,
            "free": format_bytes(free), "folder": plan.folder, "short": needed > free}


@bp.route("/<snapshot>/restore")
@login_required
@setup_complete_required
def restore(task: str, snapshot: str):
    """What a restore of a file or folder does, before it starts."""
    plan = _restore_of(task, snapshot)
    if not (page := request.args.get("look")):
        return render_template("web/snapshot_remote.html", task=plan.task, store=remote_store())
    kind, total = remote_browser.measure(plan.task, snapshot, plan.path, page)
    return _part(
        "web/_remote_restore.html", task=plan.task, snapshot=snapshot, path=plan.path,
        remote=True, fetches=plan.fetches, is_dir=kind == "dir", target=plan.target,
        where=plan.where, login=plan.login, files=total.files if total.complete else None,
        size=format_bytes(total.size), complete=total.complete, room=_room(plan, total),
        aside=aside_name(plan.target, plan.now()).rsplit("/", 1)[-1],
        running=runs.is_run_active())


@bp.route("/<snapshot>/restore", methods=["POST"])
@login_required
@setup_complete_required
def start_restore(task: str, snapshot: str):
    """Start a restore in the background, and show its progress."""
    plan = _restore_of(task, snapshot)
    # The folder names the lock of the task, also when it is not there
    work_dir = (local_store() or plan.folder) / plan.task
    return restore_start.start(plan, work_dir, url_for(
        "remote_snapshots.restore", task=plan.task, snapshot=snapshot, path=plan.path))


@bp.route("/<snapshot>/download")
@login_required
@setup_complete_required
def download(task: str, snapshot: str):
    """A file as it is, or a folder, the whole snapshot included, as a zip, while it is read."""
    name, path = _place(task, snapshot)
    folder, _slash, last = path.rpartition("/")

    def back(why: str):
        flash(escape(why), "warning")
        return redirect(url_for("remote_snapshots.browse", task=name, snapshot=snapshot,
                                path=folder or None))

    try:
        sent = remote_browser.download(name, snapshot, path)
    except remote_browser.NoLook as exc:
        return back(str(exc))
    if sent.kind == "file":
        response = Response(stream_with_context(remote_browser.file_stream(sent)),
                            headers=download_headers(last))
        response.content_length = sent.size
        response.last_modified = sent.mtime
    elif browser.try_archive():
        root = last or f"{name}-{snapshot}"
        response = Response(stream_with_context(remote_browser.zip_stream(sent, root)),
                            headers=download_headers(f"{root}.zip"))
        response.call_on_close(browser.release_archive)
    else:
        sent.close()
        return back(browser.no_place())
    # Also when the download is broken off, or never starts
    response.call_on_close(sent.close)
    return response
