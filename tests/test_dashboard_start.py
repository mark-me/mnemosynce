"""Tests for starting a single task from the dashboard.

Covers the start button per configured task (also for a task that never ran),
running only the chosen task, refusing an unknown task and disabling the
buttons while a backup runs.
"""

from __future__ import annotations

from tests.test_web_concurrency import app, client, slow_backup  # noqa: F401 (fixtures)


def test_dashboard_offers_start_for_every_configured_task(client):
    """Each task in the config gets a start button, even without history."""
    html = client.get("/dashboard/").get_data(as_text=True)
    for i in range(8):
        assert f'name="task" value="t{i}"' in html
    assert "Not run yet" in html


def test_start_runs_only_that_task(client, slow_backup):
    """Posting a task name runs that task and nothing else."""
    started, release, calls = slow_backup
    resp = client.post("/schedule/run-now", data={"task": "t3"})
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/progress/")
    assert started.wait(5)
    assert calls == ["t3"]
    release.set()


def test_start_unknown_task_is_refused(client, slow_backup):
    """A task name that is not in the config starts nothing."""
    _, _, calls = slow_backup
    resp = client.post("/schedule/run-now", data={"task": "nope"})
    assert resp.status_code == 302
    assert calls == []


def test_start_buttons_disabled_while_running(client, slow_backup):
    """While a backup runs the dashboard shows the start buttons disabled."""
    started, release, _ = slow_backup
    client.post("/schedule/run-now", data={"task": "t0"})
    assert started.wait(5)
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'disabled title="A backup is already running"' in html
    release.set()


def test_refusal_ignores_foreign_referrer(client, slow_backup):
    """A forged Referer for another site does not redirect away from the app."""
    for ref in ("https://evil.example/phish", "http://localhost//evil.example/x", "//evil.example/"):
        resp = client.post(
            "/schedule/run-now", data={"task": "nope"}, headers={"Referer": ref}
        )
        assert resp.headers["Location"] == "/dashboard/", ref


def test_refusal_returns_to_local_referrer(client, slow_backup):
    """A Referer on this server is kept, as a path with its query string."""
    resp = client.post(
        "/schedule/run-now",
        data={"task": "nope"},
        headers={"Referer": "http://localhost/dashboard/history?page=2"},
    )
    assert resp.headers["Location"] == "/dashboard/history?page=2"
