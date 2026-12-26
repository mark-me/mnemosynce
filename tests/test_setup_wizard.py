"""Tests for web.setup_state and the setup wizard routes.

Covers:

- ``get_setup_status`` — each check isolated (config, ssh_key, schedule,
  connection, remote-source detection)
- ``is_setup_complete`` — both automatic (all-checks) and explicit (session
  flag) completion paths
- ``setup_complete_required`` decorator — redirect behaviour when setup is
  incomplete vs. complete
- Wizard routes — HTTP status codes, step-skipping when no remote sources,
  explicit finish endpoint

All tests run against the Flask test client in ``TestConfig`` mode (debug on,
login bypassed, isolated temp paths), so no real filesystem, SSH, or SMTP
calls are made.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from config.config import TestConfig
from web.app import create_app

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def app(tmp_path):
    """Create a Flask test-app with isolated data directories.

    Args:
        tmp_path: pytest-provided temporary directory, unique per test.

    Yields:
        Flask: A configured application instance in testing mode.
    """
    cfg = TestConfig()
    cfg.DATA_ROOT = tmp_path
    cfg.CONFIG_PATH = tmp_path / "backup_config.yml"
    cfg.DB_PATH = tmp_path / "log.db"
    cfg.SSH_KEY_DIR = tmp_path / "ssh"
    cfg.SSH_KEY_DIR.mkdir(parents=True, exist_ok=True)
    yield create_app(cfg)


@pytest.fixture()
def client(app):
    """Return a Flask test client with a fresh session context.

    Args:
        app: The Flask application fixture.

    Returns:
        FlaskClient: A test client for making HTTP requests.
    """
    return app.test_client()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write_config(app, remote: bool = True) -> None:
    """Write a minimal valid backup_config.yml.

    Args:
        app: The Flask application instance (provides CONFIG_PATH).
        remote (bool): When True the task source and the store use an SSH
            address so ``has_remote_sources`` returns True.  When False both
            are local paths.
    """
    source = "user@host:/data" if remote else "/data"
    cfg = {
        "dir_backup_local": "/mnt/local",
        "dir_backup_remote": "user@host:/mnt/remote" if remote else "/mnt/remote",
        "email_sender": "a@gmail.com",
        "email_report": "b@example.com",
        "tasks": [{"name": "T", "dir_source": source}],
    }
    Path(app.config["CONFIG_PATH"]).write_text(
        yaml.dump(cfg), encoding="utf-8"
    )


def _write_ssh_key(app, name: str = "test_key") -> None:
    """Create a stub ed25519 keypair in SSH_KEY_DIR.

    Args:
        app: The Flask application instance (provides SSH_KEY_DIR).
        name (str): Base name for the key files.
    """
    ssh_dir = Path(app.config["SSH_KEY_DIR"])
    (ssh_dir / name).write_text("PRIVATE", encoding="utf-8")
    (ssh_dir / f"{name}.pub").write_text("ssh-ed25519 AAAA test", encoding="utf-8")


def _write_schedule(app, enabled: bool = True) -> None:
    """Write a schedule into backup_config.yml (or create a minimal config with one).

    If CONFIG_PATH already exists the schedule key is merged in; otherwise a
    minimal valid config is written first so the file always passes validation.

    Args:
        app: The Flask application instance (provides CONFIG_PATH).
        enabled (bool): Whether the schedule is active.
    """
    config_path = Path(app.config["CONFIG_PATH"])
    if config_path.exists():
        cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    else:
        cfg = {
            "dir_backup_local": "/mnt/local",
            "dir_backup_remote": "user@host:/mnt/remote",
            "email_sender": "a@gmail.com",
            "email_report": "b@example.com",
            "tasks": [{"name": "T", "dir_source": "/data"}],
        }
    cfg["schedule"] = {"cron": "0 2 * * *", "enabled": enabled}
    config_path.write_text(yaml.dump(cfg), encoding="utf-8")


# ---------------------------------------------------------------------------
# get_setup_status — individual checks
# ---------------------------------------------------------------------------


class TestGetSetupStatus:
    """Unit tests for each check inside get_setup_status."""

    def test_all_false_when_data_root_empty(self, app, client):
        """All checks are False when no files exist at all."""
        with client.session_transaction() as sess:
            sess.clear()
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["config"] is False
        assert status["ssh_key"] is True   # no remote sources → auto-True
        assert status["connection"] is True
        assert status["schedule"] is False
        assert status["complete"] is False
        assert status["has_remote_sources"] is False

    def test_config_true_when_valid_file_exists(self, app, client):
        """config check passes when the YAML file is valid."""
        _write_config(app, remote=False)
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["config"] is True

    def test_config_false_for_incomplete_yaml(self, app, client):
        """config check fails when required keys are missing."""
        Path(app.config["CONFIG_PATH"]).write_text(
            "dir_backup_local: /mnt\n", encoding="utf-8"
        )
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["config"] is False

    def test_ssh_key_true_when_keypair_exists(self, app, client):
        """ssh_key check passes when at least one complete keypair is present."""
        _write_config(app, remote=True)
        _write_ssh_key(app)
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["ssh_key"] is True
        assert status["has_remote_sources"] is True

    def test_ssh_key_false_when_only_pub_exists(self, app, client):
        """ssh_key check fails when the private key file is missing."""
        _write_config(app, remote=True)
        ssh_dir = Path(app.config["SSH_KEY_DIR"])
        (ssh_dir / "test_key.pub").write_text("ssh-ed25519 AAAA", encoding="utf-8")
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["ssh_key"] is False

    def test_ssh_key_auto_true_when_no_remote_sources(self, app, client):
        """ssh_key is automatically satisfied when config has only local sources."""
        _write_config(app, remote=False)
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["has_remote_sources"] is False
        assert status["ssh_key"] is True

    def test_connection_true_when_every_host_passed(self, app, client):
        """connection check passes once every remote host passed its test."""
        _write_config(app, remote=True)
        config = yaml.safe_load(Path(app.config["CONFIG_PATH"]).read_text())
        config["dir_backup_remote"] = "store@nas:/backups"
        Path(app.config["CONFIG_PATH"]).write_text(yaml.dump(config))
        with app.app_context():
            from web.setup_state import get_setup_status, mark_connection_tested
            assert get_setup_status(app)["connection"] is False
            mark_connection_tested("user@host")
            assert get_setup_status(app)["connection"] is False  # nas not tested
            mark_connection_tested("store@nas")
            assert get_setup_status(app)["connection"] is True

    def test_test_of_a_host_not_in_the_config_does_not_count(self, app, client):
        """A test that ends after the config changed is not kept for the new
        hosts: only hosts in the current config are stored."""
        _write_config(app, remote=True)
        with app.app_context():
            from web.setup_state import get_setup_status, mark_connection_tested
            mark_connection_tested("old@gone")
            assert get_setup_status(app)["connection"] is False
        state = Path(app.config["CONFIG_PATH"]).parent / "setup_state.json"
        assert json.loads(state.read_text())["tested_hosts"] == []

    def test_status_reads_the_config_once(self, app, client, monkeypatch):
        """All checks come from one read, so a config saved meanwhile cannot
        mix old and new answers."""
        _write_config(app, remote=True)
        _write_schedule(app)
        import web.setup_state as setup_state
        reads = []
        real = setup_state._read_config
        monkeypatch.setattr(setup_state, "_read_config", lambda a: reads.append(1) or real(a))
        with app.app_context():
            setup_state.get_setup_status(app)
        assert reads == [1]

    def test_schedule_true_when_enabled(self, app, client):
        """schedule check passes when schedule.json exists and is enabled."""
        _write_schedule(app, enabled=True)
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["schedule"] is True

    def test_schedule_false_when_disabled(self, app, client):
        """schedule check fails when schedule.json exists but enabled is False."""
        _write_schedule(app, enabled=False)
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["schedule"] is False

    def test_schedule_false_when_file_absent(self, app, client):
        """schedule check fails when schedule.json does not exist."""
        with app.test_request_context():
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        assert status["schedule"] is False


# ---------------------------------------------------------------------------
# is_setup_complete — completion paths
# ---------------------------------------------------------------------------


class TestIsSetupComplete:
    """Tests for both completion paths: automatic and explicit."""

    def test_complete_when_all_checks_pass_no_remote(self, app, client):
        """Setup completes automatically when all filesystem checks pass (local only)."""
        _write_config(app, remote=False)
        _write_schedule(app)
        with app.test_request_context():
            from web.setup_state import is_setup_complete
            assert is_setup_complete(app) is True

    def test_complete_when_all_checks_pass_with_remote(self, app, client):
        """Setup completes automatically when all checks pass including SSH/connection."""
        _write_config(app, remote=True)
        _write_ssh_key(app)
        _write_schedule(app)
        with app.app_context():
            from web.setup_state import is_setup_complete, mark_connection_tested
            mark_connection_tested("user@host")
            assert is_setup_complete(app) is True

    def test_complete_via_finish_ignores_incomplete_checks(self, app, client):
        """"Finish setup" completes setup with checks still failing (no schedule,
        no key, no connection test), as long as the config is valid."""
        _write_config(app, remote=True)
        with app.app_context():
            from web.setup_state import is_setup_complete, mark_setup_complete
            assert is_setup_complete(app) is False
            mark_setup_complete()
            assert is_setup_complete(app) is True

    def test_finished_setup_needs_a_valid_config(self, app, client):
        """Without a valid config nothing can run, so the wizard comes back."""
        with app.app_context():
            from web.setup_state import is_setup_complete, mark_setup_complete
            mark_setup_complete()
            assert is_setup_complete(app) is False

    def test_incomplete_when_schedule_missing(self, app, client):
        """Setup is not complete when schedule check fails (no explicit flag)."""
        _write_config(app, remote=False)
        # No schedule
        with app.test_request_context():
            from web.setup_state import is_setup_complete
            assert is_setup_complete(app) is False

    def test_setup_state_is_stored_in_the_data_folder(self, app, client):
        """The flags live next to backup_config.yml, not in the browser session."""
        _write_config(app, remote=True)
        with app.app_context():
            from web.setup_state import mark_connection_tested, mark_setup_complete
            mark_setup_complete()
            mark_connection_tested("user@host")
        state = Path(app.config["CONFIG_PATH"]).parent / "setup_state.json"
        assert json.loads(state.read_text()) == {"complete": True, "tested_hosts": ["user@host"]}

    def test_state_that_cannot_be_written_is_reported(self, app, client, monkeypatch):
        """A failed write raises instead of passing for stored, and leaves the
        old state as it was."""
        _write_config(app, remote=True)
        import web.setup_state as setup_state

        def no_space(*a, **k):
            raise OSError("No space left on device")

        monkeypatch.setattr(setup_state.tempfile, "mkstemp", no_space)
        with app.app_context():
            with pytest.raises(OSError):
                setup_state.mark_setup_complete()
            assert setup_state.is_setup_complete(app) is False
        assert not (Path(app.config["CONFIG_PATH"]).parent / "setup_state.json").exists()

    def test_concurrent_updates_keep_every_flag(self, app, client):
        """Updates from several threads at once each land; the lock is a file
        lock, so it holds between processes too."""
        import threading
        _write_config(app, remote=True)
        config = yaml.safe_load(Path(app.config["CONFIG_PATH"]).read_text())
        config["tasks"] = [{"name": f"T{i}", "dir_source": f"u{i}@h{i}:/data"} for i in range(8)]
        Path(app.config["CONFIG_PATH"]).write_text(yaml.dump(config))
        from web.setup_state import mark_connection_tested, mark_setup_complete

        def test_host(i):
            with app.app_context():
                mark_connection_tested(f"u{i}@h{i}")

        threads = [threading.Thread(target=test_host, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        with app.app_context():
            mark_setup_complete()
        for t in threads:
            t.join()
        state_file = Path(app.config["CONFIG_PATH"]).parent / "setup_state.json"
        state = json.loads(state_file.read_text())
        assert state["complete"] is True
        assert state["tested_hosts"] == sorted(f"u{i}@h{i}" for i in range(8))

    def test_all_checks_passing_once_finishes_setup(self, app, client):
        """Setup that completed by itself stays complete when a check fails later."""
        _write_config(app, remote=True)
        _write_ssh_key(app)
        _write_schedule(app)
        with app.app_context():
            from web.setup_state import get_setup_status, is_setup_complete, mark_connection_tested
            mark_connection_tested("user@host")
            assert is_setup_complete(app) is True
            # The remote hosts change: the new one is untested
            config = yaml.safe_load(Path(app.config["CONFIG_PATH"]).read_text())
            config["tasks"][0]["dir_source"] = "other@newhost:/data"
            Path(app.config["CONFIG_PATH"]).write_text(yaml.dump(config))
            status = get_setup_status(app)
            assert status["connection"] is False
            assert status["complete"] is True

    def test_unreadable_state_file_means_not_finished(self, app, client):
        _write_config(app, remote=True)
        (Path(app.config["CONFIG_PATH"]).parent / "setup_state.json").write_text("{not json")
        with app.app_context():
            from web.setup_state import is_setup_complete
            assert is_setup_complete(app) is False

# ---------------------------------------------------------------------------
# setup_complete_required decorator
# ---------------------------------------------------------------------------


class TestSetupCompleteRequired:
    """Tests for the redirect-to-wizard decorator."""

    def test_redirects_to_setup_when_incomplete(self, app, client):
        """Dashboard redirects to /setup/ when setup is not complete."""
        # No config, no schedule — setup is incomplete
        response = client.get("/dashboard/", follow_redirects=False)
        assert response.status_code == 302
        assert "/setup/" in response.headers["Location"]

    def test_allows_access_when_complete(self, app, client):
        """Dashboard is accessible after all checks pass."""
        _write_config(app, remote=False)
        _write_schedule(app)
        response = client.get("/dashboard/", follow_redirects=False)
        assert response.status_code == 200

    def test_progress_redirects_when_incomplete(self, app, client):
        """Progress page redirects to /setup/ when setup is not complete."""
        response = client.get("/progress/", follow_redirects=False)
        assert response.status_code == 302
        assert "/setup/" in response.headers["Location"]

    def test_schedule_run_now_blocked_when_incomplete(self, app, client):
        """Run-now endpoint redirects to /setup/ when setup is not complete."""
        response = client.post("/schedule/run-now", follow_redirects=False)
        assert response.status_code == 302
        assert "/setup/" in response.headers["Location"]


# ---------------------------------------------------------------------------
# Wizard routes
# ---------------------------------------------------------------------------


class TestWizardRoutes:
    """HTTP-level tests for the setup wizard blueprint."""

    def test_setup_index_redirects_to_first_incomplete_step(self, app, client):
        """/setup/ forwards to the stores when nothing is done."""
        response = client.get("/setup/", follow_redirects=False)
        assert response.status_code == 302
        assert response.headers["Location"] == "/setup/stores"

    def test_setup_index_redirects_to_dashboard_when_complete(self, app, client):
        """/setup/ forwards to dashboard when all checks pass."""
        _write_config(app, remote=False)
        _write_schedule(app)
        response = client.get("/setup/", follow_redirects=False)
        assert response.status_code == 302
        assert "dashboard" in response.headers["Location"]

    def test_step_config_renders(self, app, client):
        """The config step page returns 200 with a YAML editor."""
        response = client.get("/setup/config")
        assert response.status_code == 200
        assert b"backup_config.yml" in response.data

    def test_step_ssh_keys_skipped_for_local_only_config(self, app, client):
        """SSH key step redirects to schedule when no remote sources are configured."""
        _write_config(app, remote=False)
        response = client.get("/setup/ssh-keys", follow_redirects=False)
        assert response.status_code == 302
        assert "schedule" in response.headers["Location"]

    def test_step_connections_skipped_for_local_only_config(self, app, client):
        """Connections step redirects to schedule when no remote sources are configured."""
        _write_config(app, remote=False)
        response = client.get("/setup/connections", follow_redirects=False)
        assert response.status_code == 302
        assert "schedule" in response.headers["Location"]

    def test_step_ssh_keys_shown_for_remote_config(self, app, client):
        """SSH key step renders normally when config has a remote source."""
        _write_config(app, remote=True)
        response = client.get("/setup/ssh-keys")
        assert response.status_code == 200
        assert b"Generate" in response.data

    def test_step_connections_shown_for_remote_config(self, app, client):
        """Connections step renders normally when config has a remote source."""
        _write_config(app, remote=True)
        response = client.get("/setup/connections")
        assert response.status_code == 200
        # The header always contains "SSH" when remote sources are configured
        assert b"SSH" in response.data
        # Verify the dynamic host details are present
        assert b"user@host" in response.data

    def test_step_schedule_renders(self, app, client):
        """The schedule step page returns 200."""
        response = client.get("/setup/schedule")
        assert response.status_code == 200
        assert b"Finish setup" in response.data

    def test_finish_stores_state_and_redirects(self, app, client):
        """POST /setup/complete stores that setup is finished and redirects to dashboard."""
        _write_config(app)
        response = client.post("/setup/complete", follow_redirects=False)
        assert response.status_code == 302
        assert "dashboard" in response.headers["Location"]
        state = Path(app.config["CONFIG_PATH"]).parent / "setup_state.json"
        assert json.loads(state.read_text())["complete"] is True

    def test_dashboard_accessible_after_explicit_finish(self, app, client):
        """Dashboard is accessible immediately after the finish endpoint is called."""
        _write_config(app, remote=True)
        client.post("/setup/complete")
        response = client.get("/dashboard/")
        assert response.status_code == 200

    def test_finished_setup_survives_a_new_login(self, app, client):
        """Logging in again (which clears the session) goes to the dashboard,
        not back into the wizard; with a remote source the connection check
        used to be lost with the session."""
        _write_config(app, remote=True)
        _write_ssh_key(app)
        _write_schedule(app)
        client.post("/setup/complete")
        app.config["APP_ENV"] = "production"
        prod = app.test_client()
        prod.post("/login", data={"username": app.config["ADMIN_USER"],
                                  "password": app.config["ADMIN_PASSWORD"]})
        response = prod.get("/dashboard/")
        assert response.status_code == 200

    def test_all_checks_pass_banner_shown_on_schedule_step(self, app, client):
        """The 'all checks passed' banner appears when filesystem checks are satisfied."""
        _write_config(app, remote=False)
        _write_schedule(app)
        response = client.get("/setup/schedule")
        assert response.status_code == 200
        assert b"setup is complete" in response.data

    def test_finish_anyway_shown_when_checks_incomplete(self, app, client):
        """'Finish setup anyway' text is shown when not all checks pass yet."""
        _write_config(app)
        response = client.get("/setup/schedule")
        assert response.status_code == 200
        assert b"Finish setup anyway" in response.data


# ---------------------------------------------------------------------------
# Changing the remote hosts
# ---------------------------------------------------------------------------


def _config_with_source(source: str) -> str:
    return yaml.dump({
        "dir_backup_local": "/mnt/local",
        "dir_backup_remote": "user@host:/mnt/remote",
        "email_sender": "a@gmail.com",
        "email_report": "b@example.com",
        "tasks": [{"name": "T", "dir_source": source}],
    })


@pytest.mark.parametrize(
    "finished, target", [(True, "/machines/"), (False, "/setup/connections")]
)
def test_changed_hosts_ask_for_a_new_connection_test(app, client, finished, target):
    """New remote hosts are tested again: on the Machines page once setup is
    finished, which it stays, and in the wizard before that."""
    _write_config(app, remote=True)
    with app.app_context():
        from web.setup_state import mark_connection_tested, mark_setup_complete
        mark_connection_tested("user@host")
        if finished:
            mark_setup_complete()
    new_config = _config_with_source("other@newhost:/data")
    response = client.post("/config/", data={"raw_yaml": new_config})
    assert response.status_code == 302
    assert response.headers["Location"] == target
    with app.app_context():
        from web.setup_state import get_setup_status
        status = get_setup_status(app)
    assert status["connection"] is False
    assert status["complete"] is finished


def test_finish_reports_a_state_it_cannot_store(app, client, monkeypatch):
    """Finish setup stays in the wizard with an error when nothing was stored."""
    _write_config(app, remote=True)

    def unwritable():
        raise OSError("Read-only file system")

    monkeypatch.setattr("web.routes.setup_wizard.mark_setup_complete", unwritable)
    response = client.post("/setup/complete")
    assert response.headers["Location"] == "/setup/schedule"


def test_ssh_test_records_its_host(app, client, monkeypatch):
    _write_config(app, remote=True)
    monkeypatch.setattr("web.routes.connections._test_ssh",
                        lambda user, host, path: {"success": True, "steps": []})
    client.post("/connections/ssh", json={"user": "user", "host": "host", "path": "/data"})
    with app.app_context():
        from web.setup_state import get_setup_status
        assert get_setup_status(app)["connection"] is True


def test_email_test_does_not_count_as_a_host_test(app, client, monkeypatch):
    _write_config(app, remote=True)
    app.config["GMAIL_ADDRESS"] = "a@example.com"
    app.config["GMAIL_PASSWORD"] = "pw"
    monkeypatch.setattr("web.routes.connections._test_email",
                        lambda *a: {"success": True, "steps": []})
    client.post("/connections/email", json={})
    with app.app_context():
        from web.setup_state import get_setup_status
        assert get_setup_status(app)["connection"] is False


# ---------------------------------------------------------------------------
# Upgrading from a version that kept setup state in the session
# ---------------------------------------------------------------------------


def _store_a_run(app) -> None:
    import sqlite3

    from backup_server.database import LogDB
    LogDB(str(app.config["DB_PATH"])).close()  # creates the table
    with sqlite3.connect(app.config["DB_PATH"]) as conn:
        conn.execute(
            "INSERT INTO task_run (id_task, dt_task_start, id_step) VALUES ('T', 1, 'backup')"
        )


def _state_file(app) -> Path:
    return Path(app.config["CONFIG_PATH"]).parent / "setup_state.json"


def test_upgrade_with_run_history_counts_as_finished(app, client):
    """An install that has run backups but has no state file yet (from before
    it existed) does not see the wizard again, and that is stored."""
    _write_config(app, remote=True)  # connection untested, no key, no schedule
    _store_a_run(app)
    with app.app_context():
        from web.setup_state import is_setup_complete
        assert is_setup_complete(app) is True
    assert json.loads(_state_file(app).read_text())["complete"] is True


def test_upgrade_without_run_history_shows_the_wizard(app, client):
    _write_config(app, remote=True)
    with app.app_context():
        from web.setup_state import is_setup_complete
        assert is_setup_complete(app) is False
    assert not _state_file(app).exists()


def test_run_history_does_not_override_a_stored_state(app, client):
    """Once the state file exists, it alone decides, so the upgrade rule
    applies only the first time."""
    _write_config(app, remote=True)
    _store_a_run(app)
    _state_file(app).write_text(json.dumps({"tested_hosts": []}))
    with app.app_context():
        from web.setup_state import is_setup_complete
        assert is_setup_complete(app) is False


def test_run_history_needs_a_valid_config(app, client):
    _store_a_run(app)
    with app.app_context():
        from web.setup_state import is_setup_complete
        assert is_setup_complete(app) is False


@pytest.mark.parametrize("tasks", [
    "not a list",
    [],
    [{"name": "T"}],                                         # no source
    [{"name": "T", "dir_source": "/a"}, {"name": "T", "dir_source": "/b"}],  # name twice
])
def test_upgrade_needs_a_task_list_that_can_run(app, client, tasks):
    _write_config(app, remote=False)
    config = yaml.safe_load(Path(app.config["CONFIG_PATH"]).read_text())
    config["tasks"] = tasks
    Path(app.config["CONFIG_PATH"]).write_text(yaml.dump(config))
    _store_a_run(app)
    with app.app_context():
        from web.setup_state import is_setup_complete
        assert is_setup_complete(app) is False
    assert not _state_file(app).exists()


def test_upgrade_does_not_add_to_a_state_written_meanwhile(app, client, monkeypatch):
    """A state file another request writes between the first check and the
    lock is left alone: the upgrade rule applies only without any file."""
    _write_config(app, remote=True)
    _store_a_run(app)
    import web.setup_state as setup_state
    real = setup_state._has_run_before

    def history_then_other_request(a):
        _state_file(app).write_text(json.dumps({"tested_hosts": []}))
        return real(a)

    monkeypatch.setattr(setup_state, "_has_run_before", history_then_other_request)
    with app.app_context():
        assert setup_state.is_setup_complete(app) is False
    assert json.loads(_state_file(app).read_text()) == {"tested_hosts": []}


def test_upgrade_finds_a_run_history_whose_path_has_uri_characters(app, client, tmp_path):
    folder = tmp_path / "data?mode=rw#x"
    folder.mkdir()
    app.config["DB_PATH"] = folder / "log.db"
    _write_config(app, remote=True)
    _store_a_run(app)
    with app.app_context():
        from web.setup_state import is_setup_complete
        assert is_setup_complete(app) is True


def test_unreadable_run_history_is_logged(app, client, caplog):
    _write_config(app, remote=True)
    Path(app.config["DB_PATH"]).write_bytes(b"not a database" * 100)
    with app.app_context():
        from web.setup_state import is_setup_complete
        assert is_setup_complete(app) is False
    assert "Cannot read the run history" in caplog.text


def test_remote_locations_keep_config_order_and_first_path():
    from web.setup_state import remote_locations
    parsed = {
        "dir_backup_remote": "store@nas:/backups",
        "tasks": [
            {"name": "A", "dir_source": "me@desk:/home"},
            {"name": "B", "dir_source": "me@desk:/etc"},
            {"name": "C", "dir_source": "/local"},
            "not a task",
        ],
    }
    assert remote_locations(parsed) == [
        {"user": "store", "host": "nas", "path": "/backups", "target": "store@nas"},
        {"user": "me", "host": "desk", "path": "/home", "target": "me@desk"},
    ]


def test_status_names_the_untested_hosts(app):
    Path(app.config["CONFIG_PATH"]).write_text(
        _config_with_source("other@newhost:/data"), encoding="utf-8"
    )
    with app.app_context():
        from web.setup_state import get_setup_status, mark_connection_tested
        mark_connection_tested("user@host")
        status = get_setup_status(app)
    assert status["connection"] is False
    assert status["untested_hosts"] == ["other@newhost"]


def test_the_machines_page_lists_the_configured_hosts(app, client):
    """The page the dashboard links to shows each configured host with its
    test status, so it is clear which host keeps the check open."""
    Path(app.config["CONFIG_PATH"]).write_text(
        _config_with_source("other@newhost:/data"), encoding="utf-8"
    )
    with app.app_context():
        from web.setup_state import mark_connection_tested, mark_setup_complete
        mark_connection_tested("user@host")
        mark_setup_complete()
    html = client.get("/machines/").get_data(as_text=True)
    store, source = html.split('id="machine-host"')[1].split('id="machine-newhost"')
    assert 'data-user="other" data-path="/data"' in source
    assert "data-badge data-tested>Tested<" in store
    assert "data-badge>Not tested<" in source


def test_dashboard_names_the_untested_hosts(app, client):
    Path(app.config["CONFIG_PATH"]).write_text(
        _config_with_source("other@newhost:/data"), encoding="utf-8"
    )
    with app.app_context():
        from web.setup_state import mark_connection_tested, mark_setup_complete
        mark_connection_tested("user@host")
        mark_setup_complete()
    html = client.get("/dashboard/").get_data(as_text=True)
    assert "Not yet tested:" in html
    assert "<code>other@newhost</code>" in html
    assert "<code>user@host</code>" not in html


def test_remote_store_with_local_sources_needs_a_connection_test(app):
    """A remote store is reached over SSH by the sync, so it has to pass a
    test even when every task source is local."""
    Path(app.config["CONFIG_PATH"]).write_text(_config_with_source("/data"), encoding="utf-8")
    with app.app_context():
        from web.setup_state import get_setup_status
        status = get_setup_status(app)
    assert status["has_remote_sources"] is True
    assert status["connection"] is False
    assert status["untested_hosts"] == ["user@host"]


@pytest.mark.parametrize("sent, tested", [
    ("/data/a@b:c", "/data/a@b:c"),
    ("jan@pibackup:/some/dir", "/some/dir"),
])
def test_ssh_test_strips_only_a_pasted_remote_spec(app, client, monkeypatch, sent, tested):
    _write_config(app, remote=True)
    seen = {}

    def fake(user, host, path):
        seen["path"] = path
        return {"success": True, "steps": []}

    monkeypatch.setattr("web.routes.connections._test_ssh", fake)
    client.post("/connections/ssh", json={"user": "user", "host": "host", "path": sent})
    assert seen["path"] == tested


def test_failed_ssh_test_reports_an_earlier_pass(app, client, monkeypatch):
    """A failing test does not undo an earlier pass; the reply says the host
    still counts as tested, so the page shows what the dashboard counts."""
    _write_config(app, remote=True)
    with app.app_context():
        from web.setup_state import mark_connection_tested
        mark_connection_tested("user@host")
    monkeypatch.setattr("web.routes.connections._test_ssh",
                        lambda user, host, path: {"success": False, "steps": []})
    data = client.post("/connections/ssh", json={"user": "user", "host": "host"}).get_json()
    assert data["success"] is False
    assert data["tested"] is True
