"""Tests for starting a single task from the dashboard.

Covers the start button per configured task (also for a task that never ran),
running only the chosen task, refusing an unknown task, a broken task list,
redirects that never follow the Referer header, escaping of request input in
flash messages, and disabling every button while a backup runs.
"""

from __future__ import annotations

import re

import pytest

from tests.test_web_concurrency import app, client, slow_backup  # noqa: F401 (fixtures)

TASKS = [f"t{i}" for i in range(8)]


def _start_buttons(html: str) -> dict[str, str]:
    """Map each task name to the <button> tag of its start form."""
    forms = re.findall(
        r'<form method="post" action="/schedule/run-now"[^>]*>\s*'
        r'<input type="hidden" name="task" value="([^"]*)">\s*(<button[^>]*>)',
        html,
    )
    return dict(forms)


def test_dashboard_offers_start_for_every_configured_task(client):
    """Each task in the config gets an enabled start button and a history link,
    even without history."""
    html = client.get("/dashboard/").get_data(as_text=True)
    buttons = _start_buttons(html)
    assert sorted(buttons) == sorted(TASKS)
    for name, tag in buttons.items():
        assert 'type="submit"' in tag
        assert f'aria-label="Start {name} now"' in tag
        assert "disabled" not in tag
        assert f'href="/dashboard/history/{name}"' in html
    assert "Not run yet" in html


def test_start_buttons_disabled_while_running(client, slow_backup):
    """While a backup runs every start button is disabled."""
    started, release, _ = slow_backup
    client.post("/schedule/run-now", data={"task": "t0"})
    assert started.wait(5)
    buttons = _start_buttons(client.get("/dashboard/").get_data(as_text=True))
    assert sorted(buttons) == sorted(TASKS)
    assert all(" disabled " in tag for tag in buttons.values())
    release.set()


def test_start_runs_only_that_task(client, slow_backup):
    """Posting a task name hands that task, and only that, to the backup."""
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


@pytest.mark.parametrize(
    "referer",
    [
        "https://evil.example/phish",
        "//evil.example/",
        "http://localhost/dashboard/history?page=2",
    ],
)
def test_refusal_redirects_to_fixed_page(client, slow_backup, referer):
    """A refusal goes to the dashboard whatever the Referer header says."""
    resp = client.post(
        "/schedule/run-now", data={"task": "nope"}, headers={"Referer": referer}
    )
    assert resp.headers["Location"] == "/dashboard/"


def test_unknown_task_name_is_escaped_in_message(client, slow_backup):
    """A task name with markup is shown as text, not run as HTML."""
    resp = client.post(
        "/schedule/run-now",
        data={"task": "<script>alert(1)</script>"},
        follow_redirects=True,
    )
    html = resp.get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


@pytest.mark.parametrize(
    "content",
    [
        "tasks: [unclosed",
        "- just\n- a list\n",
        "tasks: 5\n",
        "tasks:\n  - name: a\n  - name: a\n",
    ],
)
def test_broken_task_list_is_reported(app, client, slow_backup, content):
    """A config whose task list cannot be used shows an error on the dashboard,
    offers no start buttons, and refuses to start a task."""
    app.config["CONFIG_PATH"].write_text(content, encoding="utf-8")
    html = client.get("/dashboard/").get_data(as_text=True)
    assert "The task list in the configuration cannot be read" in html
    assert _start_buttons(html) == {}

    resp = client.post("/schedule/run-now", data={"task": "a"}, follow_redirects=True)
    assert "Cannot start a task" in resp.get_data(as_text=True)
    assert slow_backup[2] == []


def test_dashboard_shows_how_long_a_task_usually_takes(app, client):  # noqa: F811
    from backup_server.database import LogDB
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.add_task_run({"name": "t1", "success": True, "dt_task_start": 100.0,
                         "dt_task_end": 100.0 + 12 * 60, "steps": [
                             {"step": "backup", "dir_from": "/s", "dir_to": "/d", "success": True,
                              "dt_start": 100.0, "dt_end": 400.0, "time_elapsed": ""}]})
    html = client.get("/dashboard/").get_data(as_text=True)
    row = re.search(r"<tr>\s*<td class=\"fw-semibold\">\s*t1\b.*?</tr>", html, re.S).group(0)
    assert "12 min" in row
    assert 'title="backup 5 min"' in row
    other = re.search(r"<tr>\s*<td class=\"fw-semibold\">\s*t2\b.*?</tr>", html, re.S).group(0)
    assert "—" in other
