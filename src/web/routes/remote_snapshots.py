"""The snapshots of a task on the remote store, and their folders.

GET /snapshots/<task>/remote/                        — the snapshots there
GET /snapshots/<task>/remote/<snapshot>/?path=<path> — a folder of one

Both give a page without what is on the remote store, so it opens at once, also when the other
machine is off. Its script (``static/js/remote_snapshots.js``) asks the same address with
``look=<a name for the open page>`` for that part; when it cannot be had, the answer is the reason
as text. They only read; ``web.remote_browser`` does the looking.
"""

from flask import Blueprint, Response, abort, render_template, request, url_for

from backup_server.retention import SNAPSHOT_RE
from backup_server.snapshot_entries import NotInSnapshot, split_path
from web import remote_browser
from web import snapshot_browser as browser
from web.auth import login_required
from web.setup_guard import setup_complete_required
from web.snapshot_folder import as_page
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


@bp.route("/<snapshot>/")
@login_required
@setup_complete_required
def browse(task: str, snapshot: str):
    """A folder of a snapshot there: its folders, files and links."""
    name = _task(task)
    path = request.args.get("path", "").strip("/")
    try:
        split_path(path)
    except NotInSnapshot:
        abort(404)
    if not SNAPSHOT_RE.fullmatch(snapshot):
        abort(404)
    if page := request.args.get("look"):
        entries, total = remote_browser.folder(name, snapshot, path, page)
        return _part("web/_remote_folder.html", task=name, snapshot=snapshot,
                     **as_page(entries, total, path, lambda inside: url_for(
                         "remote_snapshots.browse", task=name, snapshot=snapshot, path=inside)))
    return render_template("web/snapshot_remote.html", task=name, store=remote_store())
