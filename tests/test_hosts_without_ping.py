"""The connection test: SSH decides, a ping without an answer is a warning.

The engine's side (backup and sync) is in test_backup_task.py, and the time
limit of the scripts' ssh in test_backup_script.py.
"""

import subprocess

import pytest

from web.routes import connections


@pytest.fixture()
def fake_run(monkeypatch, app):
    """subprocess.run in the connections module, answering by command: ``ping``,
    ``exit`` (SSH login) or ``test`` (the folder). Records the commands."""
    results: dict = {}
    calls: list = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        key = "ping" if cmd[0] == "ping" else cmd[-1].split()[0]
        returncode, stderr = results.get(key, (0, ""))
        return subprocess.CompletedProcess(cmd, returncode, stdout="", stderr=stderr)

    monkeypatch.setattr(connections.subprocess, "run", run)
    with app.app_context():  # the SSH commands read the SSH config's path
        yield results, calls


def test_a_host_that_drops_ping_passes_when_ssh_works(fake_run):
    results, _ = fake_run
    results["ping"] = (1, "")

    result = connections._test_ssh("user", "pc", "/data")

    assert result["success"] is True
    ping, ssh, folder = result["steps"]
    assert ping == {"label": "Ping pc", "ok": False, "warning": True,
                    "detail": "No answer (SSH may still work)"}
    assert ssh["ok"] and folder["ok"]


def test_a_host_that_is_off_names_ping_and_ssh(fake_run):
    results, calls = fake_run
    results["ping"] = (1, "")
    results["exit"] = (255, "ssh: connect to host pc port 22: Connection timed out")

    result = connections._test_ssh("user", "pc", "/data")

    assert result["success"] is False
    assert result["steps"][1]["detail"] == (
        "No answer to ping and no SSH connection: "
        "ssh: connect to host pc port 22: Connection timed out"
    )
    assert len(result["steps"]) == 2  # the folder is not tested
    assert "ConnectTimeout=5" in calls[1]


def test_a_host_that_answers_ping_but_refuses_ssh(fake_run):
    results, _ = fake_run
    results["exit"] = (255, "Permission denied (publickey).")

    result = connections._test_ssh("user", "pc", "")

    assert result["success"] is False
    assert result["steps"][0]["ok"] is True
    assert result["steps"][0]["warning"] is False
    assert result["steps"][1]["detail"] == "Permission denied (publickey)."


@pytest.mark.parametrize("page", ["connections.html", "wizard_connections.html"])
def test_both_test_pages_show_a_warning_step(page):
    from pathlib import Path

    web = Path(connections.__file__).parents[1]
    assert "js/connection_steps.js" in (web / "templates" / "web" / page).read_text()
    script = (web / "static" / "js" / "connection_steps.js").read_text()
    assert "step.warning" in script
    assert "bi-exclamation-triangle-fill text-warning" in script
