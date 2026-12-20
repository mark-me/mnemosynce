"""The health check for Docker and monitoring tools (#101)."""

import time

import pytest
import yaml

from backup_server.database import LogDB
from tests.helpers import make_step, make_task_status
from web.missed_runs import write_heartbeat

DAY = 86400.0


@pytest.fixture
def health(app, monkeypatch):
    """A client that is not logged in, of an app with a finished setup whose
    scheduler just wrote its heartbeat."""
    monkeypatch.setattr("web.health.is_setup_complete", lambda app: True)
    write_heartbeat(app.config["DATA_ROOT"])
    return app.test_client()


def _config(app, tasks):
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "schedule": {"cron": "0 4 * * *", "enabled": True},
        "tasks": [{"name": name, "dir_source": "/s"} for name in tasks],
    }))


def _success(app, name, end):
    steps = [make_step(step, True) for step in ("backup", "retention", "sync")]
    status = make_task_status(name, success=True, steps=steps)
    status["dt_task_start"], status["dt_task_end"] = end - 600, end
    for step in steps:
        step["dt_start"], step["dt_end"] = end - 600, end - 300
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.add_task_run(status)


def _beat(app, ago):
    (app.config["DATA_ROOT"] / "heartbeat").write_text(str(time.time() - ago))


# --- /health ------------------------------------------------------------------------


def test_health_answers_ok_without_a_login(health):
    resp = health.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}
    assert resp.headers["Cache-Control"] == "no-store"


def test_health_answers_a_head_request(health):
    assert health.head("/health").status_code == 200


def test_health_fails_when_the_scheduler_stopped(app, health):
    _beat(app, 10 * 60)
    resp = health.get("/health")
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "unhealthy",
                               "reason": "The scheduler has not run for 10 minutes"}


def test_a_heartbeat_a_little_late_is_still_fine(app, health):
    _beat(app, 150)
    assert health.get("/health").status_code == 200


def test_health_fails_when_the_scheduler_never_started(app):
    resp = app.test_client().get("/health")
    assert resp.status_code == 503
    assert resp.get_json()["reason"] == "The scheduler has not started"


def test_health_does_not_care_about_late_backups_or_the_setup(app, monkeypatch):
    monkeypatch.setattr("web.health.is_setup_complete", lambda app: False)
    _config(app, ["home"])
    _success(app, "home", time.time() - 30 * DAY)
    write_heartbeat(app.config["DATA_ROOT"])
    assert app.test_client().get("/health").status_code == 200


def test_a_running_backup_does_not_make_it_unhealthy(app, health, slow_backup):
    from web.scheduler import release_run, try_reserve_run
    assert try_reserve_run()
    try:
        assert health.get("/health").status_code == 200
    finally:
        release_run()


# --- /health/backups ----------------------------------------------------------------


def test_backups_ok_when_no_task_is_late(app, health):
    _config(app, ["home", "photos"])
    _success(app, "home", time.time() - DAY)
    _success(app, "photos", time.time() - DAY)
    resp = health.get("/health/backups")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok", "tasks": 2, "late": 0}


def test_backups_fail_when_a_task_is_late_without_naming_it(app, health):
    _config(app, ["home", "photos"])
    _success(app, "home", time.time() - DAY)
    _success(app, "photos", time.time() - 5 * DAY)
    resp = health.get("/health/backups")
    assert resp.status_code == 503
    assert resp.get_json() == {
        "status": "unhealthy", "tasks": 2, "late": 1,
        "reason": "1 of 2 tasks has had no successful backup for too long",
    }
    assert "photos" not in resp.get_data(as_text=True)


def test_backups_agree_with_the_dashboard(app, health, client):
    _config(app, ["home"])
    _success(app, "home", time.time() - 5 * DAY)
    assert health.get("/health/backups").get_json()["late"] == 1
    assert "1 task without a successful backup" in client.get("/dashboard/").get_data(as_text=True)


def test_backups_fail_before_the_setup_is_finished(app, monkeypatch):
    monkeypatch.setattr("web.health.is_setup_complete", lambda app: False)
    write_heartbeat(app.config["DATA_ROOT"])
    resp = app.test_client().get("/health/backups")
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "unhealthy", "reason": "The setup is not finished"}


def test_backups_fail_when_the_scheduler_stopped(app, health):
    _config(app, ["home"])
    _beat(app, 3600)
    resp = health.get("/health/backups")
    assert resp.status_code == 503
    assert resp.get_json()["reason"] == "The scheduler has not run for 60 minutes"


def test_backups_fail_on_a_broken_config_without_quoting_it(app, health):
    app.config["CONFIG_PATH"].write_text(yaml.dump({"tasks": [{"name": "secret-host"},
                                                              {"name": "secret-host"}]}))
    resp = health.get("/health/backups")
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "unhealthy",
                               "reason": "The configuration cannot be read"}


def test_a_check_that_breaks_answers_503(app, health, monkeypatch):
    def broken(*args):
        raise RuntimeError("/srv/private/path")

    monkeypatch.setattr("web.health.late_tasks", broken)
    _config(app, ["home"])
    resp = health.get("/health/backups")
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "unhealthy", "reason": "The check failed"}
