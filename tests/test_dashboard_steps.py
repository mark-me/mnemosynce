"""The steps of the recent runs on the dashboard: what went wrong, and what only did not run
because of it (#283)."""

import re

import pytest

from backup_server.database import INTERRUPTED_STEP, NOT_REACHED_STEP, LogDB
from backup_server.space import NO_SNAPSHOT
from backup_server.stop import NOT_RUN_STEP, PREVIOUS_FAILED, STOPPED_STEP
from tests.helpers import make_step, make_task_status

UNREACHABLE = "Cannot reach host 'nas': no answer to ping and no SSH connection as 'me'"
RED, GREY, GREEN = "bg-danger", "bg-secondary", "bg-success"
DONE = (GREEN, "succeeded")
SKIPPED = (GREY, "skipped")
NOT_RUN = (GREY, "not run")


def _step(name: str, reason: str | None = None, ran: bool = False) -> dict:
    """A step that succeeded, or with *reason* one that did not; *ran* when it took time."""
    step = make_step(name, reason is None)
    return step if reason is None else {
        **step, "skip_reason": reason, "dt_end": step["dt_start"] + (5 if ran else 0)}


@pytest.fixture
def badges(app, client, monkeypatch):
    """The badges of one run on the dashboard: per step its colour, and what it says."""
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda *a, **k: True)

    def show(steps: list[dict], interrupted: bool = False, **status) -> dict[str, tuple[str, str]]:
        with LogDB(str(app.config["DB_PATH"])) as db, db.db:
            db._insert_run(make_task_status("t0", success=False, steps=steps) | status,
                           interrupted=interrupted)
        page = client.get("/dashboard/").get_data(as_text=True)
        pills = page.split("<!-- Step pills -->")[1].split("</div>")[0]
        return {name: (colour, said) for colour, name, said in re.findall(
            r'<span class="badge (\S+)[^"]*">\s*<i[^>]*></i>\s*(\w+)'
            r'<span class="visually-hidden">: ([\w ]+)</span>', pills)}
    return show


def test_the_steps_after_one_that_failed_are_skipped(badges):
    assert badges([
        _step("backup", "The step failed: disk full", ran=True),
        _step("retention", PREVIOUS_FAILED),
        _step("sync", PREVIOUS_FAILED), _step("space", NO_SNAPSHOT),
    ]) == {"backup": (RED, "failed"), "retention": SKIPPED, "sync": SKIPPED, "space": SKIPPED}


def test_the_step_that_is_the_cause_is_failed_also_when_it_did_not_run(badges):
    """The history says "Skipped" with the reason below it; the badge here has no reason."""
    assert badges([
        _step("backup"), _step("retention"), _step("sync", UNREACHABLE), _step("space"),
    ]) == {"backup": DONE, "retention": DONE, "sync": (RED, "failed"), "space": DONE}


def test_a_run_that_could_not_start_has_one_step_that_failed(badges):
    assert badges([
        _step("backup", UNREACHABLE), _step("retention", PREVIOUS_FAILED),
        _step("sync", PREVIOUS_FAILED), _step("space", NO_SNAPSHOT),
    ]) == {"backup": (RED, "failed"), "retention": SKIPPED, "sync": SKIPPED, "space": SKIPPED}


def test_the_steps_an_interrupted_run_did_not_reach_are_not_run(badges):
    assert badges([_step("backup", INTERRUPTED_STEP), _step("retention", NOT_REACHED_STEP),
                   _step("sync", NOT_REACHED_STEP)], interrupted=True) \
        == {"backup": ("bg-warning", "interrupted"), "retention": NOT_RUN, "sync": NOT_RUN}


def test_a_stopped_run_is_as_it_was(badges):
    assert badges([_step("backup", STOPPED_STEP, ran=True), _step("retention", NOT_RUN_STEP),
                   _step("sync", NOT_RUN_STEP)], stopped=True) \
        == {"backup": (GREY, "stopped"), "retention": NOT_RUN, "sync": NOT_RUN}
