"""The user guide of this version, served by the web app under /help/."""

import importlib.util
import tomllib
from pathlib import Path

import pytest

from web.docs import DEFAULT_DOCS_URL, docs_url

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_help", ROOT / "docs-site" / "build_help.py")
build_help = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_help)


@pytest.fixture
def built(app, tmp_path):
    """A help as build_help.py leaves it, with a page and an image."""
    help_dir = tmp_path / "help"
    for page in ("user", "user/monitoring"):
        (help_dir / page).mkdir(parents=True, exist_ok=True)
        (help_dir / page / "index.html").write_text(f"<title>{page}</title>")
    (help_dir / "images").mkdir()
    (help_dir / "images" / "logo.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("not help")
    app.config.update(HELP_DIR=help_dir, DOCS_URL="")
    return help_dir


# --- the help links -----------------------------------------------------------------


def test_the_help_links_go_to_the_help_of_this_version(app, built):
    with app.test_request_context():
        assert docs_url("user/monitoring", "the-remote-store") == \
            "/help/user/monitoring/#the-remote-store"
        assert docs_url() == "/help/user/"


def test_without_the_help_the_links_go_to_the_published_docs(app, tmp_path):
    app.config.update(HELP_DIR=tmp_path / "not-built", DOCS_URL="")
    with app.test_request_context():
        assert docs_url("user/scheduling") == f"{DEFAULT_DOCS_URL}user/scheduling/"


def test_docs_url_sends_the_links_elsewhere(app, built):
    app.config["DOCS_URL"] = "https://docs.example/mnemosynce"
    with app.test_request_context():
        assert docs_url("user/scheduling") == "https://docs.example/mnemosynce/user/scheduling/"


# --- serving it ---------------------------------------------------------------------


def test_the_help_needs_no_login(app, built):
    app.config["APP_ENV"] = "production"
    client = app.test_client()
    assert client.get("/dashboard/").status_code == 302  # the app itself does
    response = client.get("/help/user/monitoring/")
    assert response.status_code == 200
    assert b"<title>user/monitoring</title>" in response.data


def test_the_help_opens_on_the_user_guide(app, built):
    response = app.test_client().get("/help/")
    assert response.status_code == 302
    assert response.headers["Location"] == "/help/user/"


def test_a_page_without_its_slash_is_sent_to_it(app, built):
    response = app.test_client().get("/help/user/monitoring")
    assert response.status_code == 302
    assert response.headers["Location"] == "/help/user/monitoring/"


def test_files_of_the_help_are_served(app, built):
    assert app.test_client().get("/help/images/logo.svg").data == b"<svg/>"


@pytest.mark.parametrize("path", ["/help/user/nothing/", "/help/missing.css",
                                  "/help/..%2Fsecret.txt", "/help/%2E%2E/secret.txt"])
def test_nothing_else_is_served(app, built, path):
    assert app.test_client().get(path).status_code == 404


def test_without_the_help_there_is_none(app, tmp_path):
    app.config["HELP_DIR"] = tmp_path / "not-built"
    assert app.test_client().get("/help/").status_code == 404
    assert app.test_client().get("/help/user/").status_code == 404


# --- building it --------------------------------------------------------------------


def _site_config() -> dict:
    return tomllib.loads((ROOT / "docs-site" / "zensical.toml").read_text(encoding="utf-8"))


def test_the_help_holds_the_user_guide_only(tmp_path):
    config = build_help.help_config(_site_config(), tmp_path / "docs", tmp_path / "site")
    pages = []

    def walk(items):
        for item in items:
            for value in item.values():
                walk(value) if isinstance(value, list) else pages.append(value)

    walk(config["project"]["nav"])
    assert pages and all(p.startswith("user/") for p in pages)
    assert "user/monitoring.md" in pages
    assert config["project"]["theme"]["font"] is False
    assert (config["project"]["docs_dir"], config["project"]["site_dir"]) == ("docs", "site")


def test_the_help_has_no_tabs_and_the_site_keeps_them():
    site = _site_config()
    assert "navigation.tabs" in site["project"]["theme"]["features"]
    features = build_help.help_config(site, Path("docs"), Path("site"))["project"]["theme"][
        "features"]
    assert not [f for f in features if f.startswith("navigation.tabs")]
    assert "navigation.instant" in features


def test_the_config_is_written_as_toml_that_reads_back():
    config = build_help.help_config(_site_config(), Path("docs"), Path("site"))
    assert tomllib.loads(build_help.to_toml(config)) == config


@pytest.mark.parametrize("html, found", [
    ('<script src="https://unpkg.com/x.js"></script>', True),
    ('<link rel="stylesheet" href="//fonts.example/x.css">', True),
    ('<link href="https://fonts.googleapis.com/css?family=Inter">', True),
    ('<pre class="mermaid">flowchart LR</pre>', True),
    ('<script src="../assets/javascripts/bundle.js"></script>', False),
    ('<a href="https://crontab.guru">a link to read</a>', False),
])
def test_the_build_refuses_a_page_that_loads_from_outside(tmp_path, html, found):
    (tmp_path / "user").mkdir()
    (tmp_path / "user" / "index.html").write_text(html)
    assert bool(build_help.outside_resources(tmp_path)) is found
