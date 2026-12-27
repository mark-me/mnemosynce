"""The one list of what an export of the settings does not hold (``web.not_exported``)."""

import re
from pathlib import Path

from backup_server.mail_server import MAIL_SETTINGS
from backup_server.notify import NOTIFY_SETTINGS
from web import not_exported

GUIDE = Path(__file__).resolve().parent.parent / "docs-site/docs/user/docker.md"
#: In the table, but set by the image: a new server has its own
NOT_TOLD = {"APP_ENV", "DATA_ROOT"}


def _in_the_guide() -> set[str]:
    rows = GUIDE.read_text(encoding="utf-8").split("| Variable | Required |")[1].split("\n\n")[0]
    return {name for row in rows.splitlines()[2:]
            for name in re.findall(r"`([A-Z_]+)`", row.split("|")[1])}


def test_every_variable_of_the_guide_is_on_the_list():
    there = _in_the_guide()
    assert {"SECRET_KEY", "TZ", *NOT_TOLD} <= there, "the table is read"
    assert set(not_exported.VARIABLES) == there - NOT_TOLD, (
        "Add it to web/not_exported.py, or to NOT_TOLD when a new server needs no value for it")
    assert len(not_exported.VARIABLES) == len(set(not_exported.VARIABLES))
    assert {*MAIL_SETTINGS, *NOTIFY_SETTINGS} <= set(not_exported.VARIABLES)


def test_what_to_set_names_each_kind(monkeypatch):
    monkeypatch.setattr(not_exported, "_", lambda text: text)
    told = not_exported.to_set()
    for name in ("ADMIN_PASSWORD", "SMTP_HOST", "GMAIL_PASSWORD", "NOTIFY_SERVICE", "WEB_URL",
                 "SECRET_KEY", "TZ", "TRUSTED_PROXIES", "DOCS_URL", "The mounts"):
        assert any(name in text for text in told), name


def test_only_the_names_that_are_set_are_told(monkeypatch):
    for name in not_exported.VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DOCS_URL", "https://docs.example")
    monkeypatch.setenv("SMTP_PASSWORD", "hush")
    monkeypatch.setenv("TZ", "")
    assert not_exported.set_here() == ["DOCS_URL", "SMTP_PASSWORD"]
