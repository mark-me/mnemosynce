"""The version shown in the web UI's footer."""

from importlib import metadata

import pytest

from config.version import app_version
from web.version import release_url


def test_version_from_the_image(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "0.4.1")
    assert app_version() == "0.4.1"


@pytest.mark.parametrize("env", ["", "dev"])
def test_version_of_the_installed_package_without_one_from_the_image(monkeypatch, env):
    monkeypatch.setenv("APP_VERSION", env)
    assert app_version() == metadata.version("backup-server")


def test_version_is_dev_when_nothing_tells_it(monkeypatch):
    monkeypatch.delenv("APP_VERSION", raising=False)

    def missing(name):
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr("config.version.metadata.version", missing)
    assert app_version() == "dev"


@pytest.mark.parametrize("version, url", [
    ("0.4.1", "https://github.com/mark-me/mnemosynce/releases/tag/v0.4.1"),
    ("0.4.1+dev.3.abcd1234", None),
    ("dev", None),
])
def test_release_url_only_for_a_release(version, url):
    assert release_url(version) == url


def test_footer_links_a_release_to_its_notes(app, client):
    app.config["APP_VERSION"] = "0.4.1"
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'href="https://github.com/mark-me/mnemosynce/releases/tag/v0.4.1"' in html
    assert ">v0.4.1</a>" in html


def test_footer_shows_a_branch_build_without_a_link(app, client):
    app.config["APP_VERSION"] = "0.4.1+dev.3.abcd1234"
    html = client.get("/dashboard/").get_data(as_text=True)
    assert '<span class="visually-hidden">Version</span> 0.4.1+dev.3.abcd1234' in html
    assert "releases/tag" not in html
