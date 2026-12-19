"""Every request that can change something needs the session's CSRF token."""

import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).parent.parent / "src" / "web" / "templates" / "web"


@pytest.fixture()
def csrf_client(app, monkeypatch):
    """A client of an app that enforces login and the CSRF token, as in production."""
    app.config["APP_ENV"] = "production"
    app.config["CSRF_ENABLED"] = True
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda *a, **k: True)
    return app.test_client()


def _token(client, path="/login") -> str:
    html = client.get(path).get_data(as_text=True)
    return re.search(r'<meta name="csrf-token" content="([^"]+)">', html).group(1)


def _login(client) -> None:
    cfg = client.application.config
    resp = client.post(
        "/login",
        data={
            "username": cfg["ADMIN_USER"],
            "password": cfg["ADMIN_PASSWORD"],
            "csrf_token": _token(client),
        },
    )
    assert resp.status_code == 302, resp.get_data(as_text=True)


def test_every_post_form_carries_the_token():
    """A form without the field would be refused once it is posted."""
    missing = []
    for template in sorted(TEMPLATES.glob("*.html")):
        text = template.read_text(encoding="utf-8")
        for form in re.findall(r'<form\s+method="post".*?</form>', text, re.S):
            if "csrf_field()" not in form:
                missing.append(f"{template.name}: {' '.join(form.split())[:80]}")
    assert not missing, "\n".join(missing)


def test_a_form_without_the_token_is_refused_and_changes_nothing(csrf_client, app):
    _login(csrf_client)
    before = app.config["CONFIG_PATH"].read_text()

    resp = csrf_client.post("/config/reset")

    assert resp.status_code == 400
    assert "Reload it and try again" in resp.get_data(as_text=True)
    assert app.config["CONFIG_PATH"].read_text() == before


def test_a_form_with_the_token_goes_through(csrf_client):
    _login(csrf_client)
    token = _token(csrf_client, "/schedule/")

    resp = csrf_client.post("/schedule/run-now", data={"task": "t0", "csrf_token": token})

    assert resp.status_code == 302


def test_a_token_of_another_session_is_refused(csrf_client, app):
    other = app.test_client()
    stolen = _token(other)
    _login(csrf_client)

    resp = csrf_client.post("/schedule/run-now", data={"task": "t0", "csrf_token": stolen})

    assert resp.status_code == 400


def test_a_script_sends_the_token_in_a_header(csrf_client):
    _login(csrf_client)
    token = _token(csrf_client, "/connections/")
    body = {"user": "u", "host": "h", "path": "/p"}

    refused = csrf_client.post("/connections/ssh", json=body)
    allowed = csrf_client.post("/connections/ssh", json=body, headers={"X-CSRF-Token": token})

    assert refused.status_code == 400
    assert refused.get_json()["success"] is False
    assert "Reload it and try again" in refused.get_json()["error"]
    assert allowed.status_code != 400


def test_the_login_form_needs_the_token_too(csrf_client):
    cfg = csrf_client.application.config
    resp = csrf_client.post(
        "/login", data={"username": cfg["ADMIN_USER"], "password": cfg["ADMIN_PASSWORD"]}
    )
    assert resp.status_code == 400
    with csrf_client.session_transaction() as sess:
        assert not sess.get("logged_in")


def test_logging_in_gives_a_new_token(csrf_client):
    before = _token(csrf_client)
    _login(csrf_client)
    with csrf_client.session_transaction() as sess:
        after = sess["_csrf_token"]  # set by the login itself, not by the next page
    assert after != before
    assert _token(csrf_client, "/schedule/") == after


def test_logout_is_a_post_with_the_token(csrf_client):
    _login(csrf_client)
    assert csrf_client.get("/logout").status_code == 405
    assert csrf_client.post("/logout").status_code == 400

    resp = csrf_client.post("/logout", data={"csrf_token": _token(csrf_client, "/schedule/")})

    assert resp.status_code == 302
    with csrf_client.session_transaction() as sess:
        assert not sess.get("logged_in")


def test_every_page_has_the_token_and_the_fetch_wrapper(csrf_client):
    _login(csrf_client)
    html = csrf_client.get("/dashboard/").get_data(as_text=True)
    assert '<meta name="csrf-token"' in html
    assert 'headers.set("X-CSRF-Token", token)' in html
