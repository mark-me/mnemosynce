"""Tests for the code-scanning fixes in the web app.

Covers:

- Redirects: ``?next=`` only selects allowed pages; the login returns to the
  page kept in the session, and only to a path on this site.
- Error details from exceptions stay in the server log, not in JSON responses.
- Every script and stylesheet comes from Mnemosynce itself, not from another site.
- The connection pages' JavaScript parses (checked with node when present).
"""

from __future__ import annotations

import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from web.redirects import local_path


class _PageParser(HTMLParser):
    """Collect external scripts and stylesheets, and inline script bodies.

    Uses the HTML parser rather than regular expressions, so tag and attribute
    case, quoting and line breaks are handled as a browser would.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.external: list[dict] = []  # attributes of <script src> and <link rel=stylesheet>
        self.inline_scripts: list[str] = []
        self._in_script = False

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "script":
            if a.get("src"):
                self.external.append(a)
            else:
                self._in_script = True
                self.inline_scripts.append("")
        elif tag == "link" and a.get("rel") == "stylesheet":
            self.external.append(a)

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False

    def handle_data(self, data):
        if self._in_script:
            self.inline_scripts[-1] += data


def _parse(html: str) -> _PageParser:
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    return parser


@pytest.fixture()
def prod_client(app):
    """A client of an app that enforces login, as in production."""
    app.config["APP_ENV"] = "production"
    return app.test_client()


def app_admin(c):
    return c.application.config["ADMIN_USER"]


# --- redirects ---------------------------------------------------------------


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/dashboard/", "/dashboard/"),
        ("/dashboard/history/t1", "/dashboard/history/t1"),
        ("/dashboard/history?page=2", "/dashboard/history?page=2"),
        ("/?q=a:b", "/?q=a:b"),
        (None, None),
        ("", None),
        ("dashboard", None),
        ("//evil.example/", None),
        ("/\\evil.example/", None),
        ("https://evil.example/", None),
        ("/https:/evil", None),
    ],
)
def test_local_path(path, expected):
    assert local_path(path) == expected


def _login_url(c, path: str) -> str:
    """Request *path* without being logged in; return the login URL given."""
    resp = c.get(path)
    assert resp.status_code == 302
    return resp.headers["Location"]


def _login_at(c, login_url: str):
    return c.post(
        login_url,
        data={"username": app_admin(c), "password": c.application.config["ADMIN_PASSWORD"]},
    )


def test_login_returns_to_requested_page_with_query(prod_client):
    login_url = _login_url(prod_client, "/dashboard/history?page=2")
    assert login_url.startswith("/login?r=")
    assert "dashboard" not in login_url  # the page itself stays on the server
    assert _login_at(prod_client, login_url).headers["Location"] == "/dashboard/history?page=2"


def test_unauthenticated_request_sets_no_cookie(prod_client):
    """A request made before logging in leaves the session cookie alone, so a
    late response cannot replace the cookie of a login made meanwhile."""
    resp = prod_client.get("/dashboard/")
    assert resp.status_code == 302
    assert "Set-Cookie" not in resp.headers


def test_each_login_returns_to_its_own_page(prod_client):
    """Two tabs that hit the login page each return to their own page."""
    first = _login_url(prod_client, "/dashboard/history/t1")
    second = _login_url(prod_client, "/schedule/")
    assert _login_at(prod_client, first).headers["Location"] == "/dashboard/history/t1"
    with prod_client.session_transaction() as sess:
        sess.clear()
    assert _login_at(prod_client, second).headers["Location"] == "/schedule/"


def test_login_target_is_used_once(prod_client):
    login_url = _login_url(prod_client, "/schedule/")
    _login_at(prod_client, login_url)
    with prod_client.session_transaction() as sess:
        sess.clear()
    assert _login_at(prod_client, login_url).headers["Location"] == "/"


def test_overlong_page_is_not_kept(prod_client):
    login_url = _login_url(prod_client, "/dashboard/history?x=" + "a" * 5000)
    assert login_url == "/login"
    assert _login_at(prod_client, login_url).headers["Location"] == "/"


@pytest.mark.parametrize(
    "query",
    [
        {"next": "https://evil.example/"},
        {"next": "//attacker.example/"},
        {"r": "https://evil.example/"},
        {"r": "made-up-token"},
    ],
)
def test_login_ignores_targets_from_the_url(prod_client, query):
    """Only a token handed out by the server selects the page after login."""
    resp = prod_client.post(
        "/login",
        query_string=query,
        data={"username": app_admin(prod_client),
              "password": prod_client.application.config["ADMIN_PASSWORD"]},
    )
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/"


def test_wrong_password_does_not_log_in(prod_client):
    resp = prod_client.post("/login", data={"username": "admin", "password": "nope"})
    assert resp.status_code == 200
    assert prod_client.get("/dashboard/").status_code == 302


@pytest.mark.parametrize(
    "next_value, expected",
    [
        ("setup.step_schedule", "/setup/schedule"),
        ("https://evil.example/", "/schedule/"),
        ("//evil.example/", "/schedule/"),
        ("auth.logout", "/schedule/"),
        (None, "/schedule/"),
    ],
)
def test_form_next_only_selects_allowed_pages(client, next_value, expected):
    query = {"next": next_value} if next_value else {}
    resp = client.post("/schedule/remove", query_string=query, data={"task_name": "t0"})
    assert resp.status_code == 302
    assert resp.headers["Location"] == expected


def test_wizard_forms_send_endpoint_names(client, monkeypatch):
    """The wizard pages post ?next=<endpoint>, which the routes accept."""
    html = client.get("/setup/schedule").get_data(as_text=True)
    assert "?next=setup.step_schedule" in html


# --- exception details -------------------------------------------------------


def test_email_test_keeps_exception_text_out_of_response(app, client, monkeypatch):
    app.config["GMAIL_ADDRESS"] = "a@example.com"
    app.config["GMAIL_PASSWORD"] = "pw"

    def boom(*a, **k):
        raise RuntimeError("internal detail /secret/path")

    monkeypatch.setattr("backup_server.mail_server.MailServer.connect", boom)
    resp = client.post("/connections/email", json={})
    body = resp.get_data(as_text=True)
    assert "secret" not in body
    assert "server log" in body


# --- nothing loaded from outside ----------------------------------------------


@pytest.mark.parametrize("page", ["/dashboard/", "/config/", "/setup/config"])
def test_pages_load_nothing_from_outside(client, page):
    """Scripts and stylesheets come from Mnemosynce itself, so no other site can
    change what runs in the page, and the UI works without internet."""
    assets = _parse(client.get(page).get_data(as_text=True)).external
    assert assets
    for attrs in assets:
        address = attrs.get("src") or attrs.get("href", "")
        assert address.startswith("/static/"), attrs
        assert client.get(address).status_code == 200, address


# --- connection page scripts -------------------------------------------------


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("page", ["/connections/", "/setup/connections"])
def test_connection_page_scripts_parse(app, client, page, tmp_path):
    # The wizard shows its connections step only for configs with remote sources.
    app.config["CONFIG_PATH"].write_text(
        "tasks:\n  - name: r\n    dir_source: user@host:/data\n", encoding="utf-8"
    )
    resp = client.get(page)
    assert resp.status_code == 200
    parsed = _parse(resp.get_data(as_text=True))
    own = [a["src"] for a in parsed.external if a.get("src", "").startswith("/static/js/")]
    assert any("connection_steps.js" in src for src in own)
    scripts = parsed.inline_scripts + [client.get(src).get_data(as_text=True) for src in own]
    for i, script in enumerate(scripts):
        f = tmp_path / f"s{i}.js"
        f.write_text(script, encoding="utf-8")
        result = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


# --- session cookie ----------------------------------------------------------


def test_session_cookie_is_not_sent_from_other_sites(prod_client):
    """A form posted from another site cannot change the configuration, which
    can hold before_backup commands, in the administrator's name."""
    resp = _login_at(prod_client, _login_url(prod_client, "/dashboard/"))
    cookie = resp.headers["Set-Cookie"]
    assert "SameSite=Lax" in cookie
    assert "HttpOnly" in cookie
