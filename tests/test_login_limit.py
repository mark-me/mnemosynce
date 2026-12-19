"""Failed logins from one client block it for a while, also with the right password."""

import pytest

from web.login_limit import FIRST_BLOCK, LONGEST_BLOCK, MAX_FAILURES, LoginLimiter


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture()
def limiter():
    clock = Clock()
    return LoginLimiter(clock=clock), clock


def test_a_few_failures_block_nothing(limiter):
    lim, _ = limiter
    for _ in range(MAX_FAILURES - 1):
        lim.failed("a")
    assert lim.blocked_for("a") == 0


def test_the_fifth_failure_blocks_for_a_minute_then_doubling_up_to_fifteen(limiter):
    lim, clock = limiter
    for _ in range(MAX_FAILURES):
        lim.failed("a")
    assert lim.blocked_for("a") == FIRST_BLOCK
    lim.failed("a")
    assert lim.blocked_for("a") == 2 * FIRST_BLOCK
    for _ in range(100):
        lim.failed("a")
    assert lim.blocked_for("a") == LONGEST_BLOCK
    clock.now += LONGEST_BLOCK
    assert lim.blocked_for("a") == 0


def test_each_client_has_its_own_count(limiter):
    lim, _ = limiter
    for _ in range(MAX_FAILURES):
        lim.failed("a")
    assert lim.blocked_for("b") == 0


def test_failures_are_forgotten_after_a_quiet_quarter_hour(limiter):
    lim, clock = limiter
    for _ in range(MAX_FAILURES - 1):
        lim.failed("a")
    clock.now += 15 * 60 + 1
    lim.failed("a")
    assert lim.blocked_for("a") == 0


def test_a_login_that_succeeds_clears_the_count(limiter):
    lim, _ = limiter
    for _ in range(MAX_FAILURES - 1):
        lim.failed("a")
    lim.succeeded("a")
    lim.failed("a")
    assert lim.blocked_for("a") == 0


# --- the login page ------------------------------------------------------------


@pytest.fixture()
def prod_client(app):
    app.config["APP_ENV"] = "production"
    return app.test_client()


def _login(client, password, **kwargs):
    return client.post(
        "/login",
        data={"username": client.application.config["ADMIN_USER"], "password": password},
        **kwargs,
    )


def test_after_five_failures_even_the_right_password_is_refused(prod_client):
    for _ in range(MAX_FAILURES):
        assert _login(prod_client, "wrong").status_code == 200

    resp = _login(prod_client, prod_client.application.config["ADMIN_PASSWORD"])

    assert resp.status_code == 429
    assert "Too many failed logins. Try again in 1 minute." in resp.get_data(as_text=True)
    with prod_client.session_transaction() as sess:
        assert not sess.get("logged_in")


def test_without_trusted_proxies_a_forwarded_address_is_ignored(prod_client):
    for i in range(MAX_FAILURES):
        _login(prod_client, "wrong", headers={"X-Forwarded-For": f"10.0.0.{i}"})

    resp = _login(prod_client, "wrong", headers={"X-Forwarded-For": "10.0.0.99"})

    assert resp.status_code == 429


def test_behind_a_trusted_proxy_each_client_has_its_own_count(tmp_path, monkeypatch):
    from config.config import TestConfig
    from web.app import create_app

    cfg = TestConfig()
    cfg.DATA_ROOT = tmp_path
    cfg.CONFIG_PATH = tmp_path / "backup_config.yml"
    cfg.DB_PATH = tmp_path / "log.db"
    cfg.SSH_KEY_DIR = tmp_path / "ssh"
    cfg.TRUSTED_PROXIES = 1
    app = create_app(cfg)
    app.config["APP_ENV"] = "production"
    client = app.test_client()
    for _ in range(MAX_FAILURES):
        _login(client, "wrong", headers={"X-Forwarded-For": "10.0.0.1"})

    blocked = _login(client, "wrong", headers={"X-Forwarded-For": "10.0.0.1"})
    other = _login(client, cfg.ADMIN_PASSWORD, headers={"X-Forwarded-For": "10.0.0.2"})

    assert blocked.status_code == 429
    assert other.status_code == 302
