"""The snapshots of a task on the remote store, and their folders.

GET /snapshots/<task>/remote/                        — the snapshots there
GET /snapshots/<task>/remote/<snapshot>/?path=<path> — a folder of one
GET /snapshots/<task>/remote/<snapshot>/download?path=<path> — a file, or a folder as zip

The first two give a page without what is on the remote store, so it opens at once, also when the
other machine is off. Its script (``static/js/remote_snapshots.js``) asks the same address with
``look=<a name for the open page>`` for that part; when it cannot be had, the answer is the reason
as text. A download that cannot start leads back to the folder, which says why. All only read;
``web.remote_browser`` does the looking.
"""

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    stream_with_context,
    url_for,
)
from markupsafe import escape

from backup_server.retention import SNAPSHOT_RE
from backup_server.snapshot_entries import NotInSnapshot, split_path
from web import remote_browser
from web import snapshot_browser as browser
from web.auth import login_required
from web.setup_guard import setup_complete_required
from web.snapshot_folder import as_page, download_headers
from web.snapshot_stores import is_gone, local_store, remote_store, task_names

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
    path = request.args.get("path", "").strip("/")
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
