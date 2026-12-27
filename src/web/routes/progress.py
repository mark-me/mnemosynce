"""The run that is going: its state, its log, and stopping it.

The Activity page (``web/routes/activity.py``) shows it, and every page asks for the state, for
the dot in the menu.

GET  /progress/          — moved to the Activity page
GET  /progress/stream    — SSE stream of log lines and state updates
GET  /progress/state     — JSON snapshot of the current run state
POST /progress/stop      — stop the backup, the check or the restore that is running
"""

import json
import logging
import threading
import time

from flask import (
    Blueprint,
    Response,
    flash,
    redirect,
    request,
    stream_with_context,
    url_for,
)

from web import runs
from web.auth import login_required
from web.i18n import _
from web.messages import run_shown
from web.run_state import state
from web.setup_guard import setup_complete_required

logger = logging.getLogger(__name__)
bp = Blueprint("progress", __name__, url_prefix="/progress")

# How long the SSE stream stays open when no run is active (seconds)
_IDLE_TIMEOUT = 30
# Interval between keepalive comments when idle (seconds)
_KEEPALIVE_INTERVAL = 5
# Most streams open at once. Each open stream holds one of gunicorn's request
# threads (8, see docker/Dockerfile) for a whole run, so the cap leaves the rest
# free for the dashboard and controls. A stream over the cap gets a 503 and the
# progress page retries a few seconds later.
MAX_STREAMS = 4
_stream_slots = threading.BoundedSemaphore(MAX_STREAMS)


@bp.route("/")
@login_required
@setup_complete_required
def index():
    """What runs now had this page of its own before v1.8.0: for a bookmark."""
    return redirect(url_for("activity.index"))


@bp.route("/stop", methods=["POST"])
@login_required
@setup_complete_required
def stop():
    """Stop the backup, the check or the restore that is running
    (``runs.stop_run``). A restore that puts back already finishes.

    The form names the run its page showed (``run``), so a click that comes
    after that run ended does not stop the next one. ``from`` says which page
    to go back to: ``dashboard``, or the Activity page.
    """
    run = request.form.get("run") or None
    if not runs.stop_run(run):
        now = state.snapshot()
        if now["active"] and now["kind"] == "restore" and run in (None, now["run"]):
            flash(_("Nothing was stopped: the files are being put back already, and that "
                    "finishes."), "info")
        else:
            flash(_("Nothing was stopped: that run has ended."), "info")
    back = "dashboard.index" if request.form.get("from") == "dashboard" else "activity.index"
    return redirect(url_for(back))


@bp.route("/state")
@login_required
@setup_complete_required
def state_json():
    """Return the current run-state snapshot as JSON.

    Requires completed setup; redirects to the wizard otherwise.

    Returns:
        A JSON ``Response`` containing the output of ``state.snapshot()``.
    """
    return Response(
        json.dumps(run_shown(state.snapshot())),
        mimetype="application/json",
    )


@bp.route("/stream")
@login_required
@setup_complete_required
def stream():
    """Server-Sent Events stream.

    Sends two event types:
        event: line   — a new log line (data: <text>)
        event: state  — a full state snapshot as JSON (data: <json>)

    The client subscribes once and receives updates until the run finishes,
    then gets a final ``state`` event and the stream closes.

    At most ``MAX_STREAMS`` streams are open at once; past that the response is
    a 503 with a ``Retry-After`` header and the page reconnects later.
    """
    if not _stream_slots.acquire(blocking=False):
        return Response(
            _("The progress is open in too many places; try again in a moment.") + "\n",
            status=503,
            mimetype="text/plain",
            headers={"Retry-After": "3"},
        )

    def generate():
        seq = 0
        idle_since = time.monotonic()

        # Send the initial state immediately so the page renders before logs arrive
        snap = run_shown(state.snapshot())
        sent = _progress_key(snap)
        yield _sse("state", json.dumps(snap))

        while True:
            snap = run_shown(state.snapshot())
            new_lines, new_seq = state.lines_from(seq)

            if new_lines:
                idle_since = time.monotonic()
                for line in new_lines:
                    yield _sse("line", line)
                seq = new_seq
                # Also push a state update so step badges refresh
                sent = _progress_key(snap)
                yield _sse("state", json.dumps(snap))

            elif snap["active"] and _progress_key(snap) != sent:
                # Progress moved without a log line, such as the sync's counters
                idle_since = time.monotonic()
                sent = _progress_key(snap)
                yield _sse("state", json.dumps(snap))

            elif not snap["active"]:
                # Run has finished (or never started) — send final state and close
                yield _sse("state", json.dumps(snap))
                yield _sse("done", "")
                return

            else:
                # Active but no new lines yet — send keepalive
                if time.monotonic() - idle_since > _KEEPALIVE_INTERVAL:
                    yield ": keepalive\n\n"
                    idle_since = time.monotonic()

            time.sleep(0.3)

    try:
        response = Response(
            stream_with_context(generate()),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",  # disable nginx buffering
            },
        )
    except BaseException:
        _stream_slots.release()
        raise
    # The server closes the response when the stream ends or the client goes
    # away (noticed at the next write: a keepalive at most every few seconds).
    response.call_on_close(_stream_slots.release)
    return response


def _progress_key(snap: dict) -> str:
    """The parts of a snapshot that change what the page shows, so a state
    event is only sent when one of them changed (not for the clock alone)."""
    return json.dumps({k: v for k, v in snap.items() if k not in ("now", "seq")}, sort_keys=True)


def _sse(event: str, data: str) -> str:
    return f"event: {event}\ndata: {data}\n\n"
