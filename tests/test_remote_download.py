"""Downloading from the remote store (#423): a file and a folder, as they come, with names full of
signs, what cannot go into an archive, and a connection that breaks.

These run the script in a folder on this machine and with an ``ssh`` that runs it here, with the
``tar`` of this machine and with BusyBox; ``test_functional.py`` has a server of its own.
"""

import http.client
import io
import os
import shutil
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
import yaml

from backup_server import remote_download
from backup_server.remote_download import Download
from backup_server.remote_snapshots import CannotLook
from backup_server.snapshot_entries import NotInSnapshot
from tests.test_remote_snapshots import DAY, ODD, _ssh, disk, store  # noqa: F401 (fixtures)
from web import snapshot_browser

pytestmark = pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")
ROOTLESS = pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
LATIN = os.fsdecode(b"caf\xe9.txt")


@pytest.fixture(params=["tar", "busybox"])
def tar(request, tmp_path, monkeypatch):
    if request.param == "busybox":
        if not shutil.which("busybox"):
            pytest.skip("needs busybox")
        (tmp_path / "box").mkdir()
        (tmp_path / "box" / "tar").write_text('#!/bin/sh\nexec busybox tar "$@"\n')
        (tmp_path / "box" / "tar").chmod(0o755)
        monkeypatch.setenv("PATH", f"{tmp_path / 'box'}:{os.environ['PATH']}")
    return request.param


@pytest.fixture
def get(monkeypatch):
    """Download, and close it again."""
    opened = []

    def start(*args, **kwargs):
        opened.append(Download(*args, **kwargs))
        return opened[-1]
    yield start
    for one in opened:
        one.close()
        assert one._proc.returncode is not None


def _all(sent) -> dict:
    """The members of a folder, with the contents of the files."""
    return {m.path: (m.kind, m.contents.read() if m.contents else m.target)
            for m in sent.members()}


# --- the engine ----------------------------------------------------------------------


@pytest.mark.parametrize("name", [n for n in [*ODD, LATIN] if "\\" not in n])
def test_a_file_whatever_its_name(get, store, disk, name):  # noqa: F811
    data = os.urandom(200_000) + b"\nmnemosynce-end 0\n"
    (disk / DAY / "sub" / name).write_bytes(data)
    sent = get(store, "docs", DAY, f"sub/{name}")
    assert (sent.kind, sent.size) == ("file", len(data))
    assert b"".join(sent.contents()) == data


def test_an_empty_file(get, store, disk):  # noqa: F811
    (disk / DAY / "none").write_text("")
    sent = get(store, "docs", DAY, "none")
    assert sent.size == 0 and list(sent.contents()) == []


def test_a_folder_with_all_that_is_in_it(get, store, disk, tar):  # noqa: F811
    folder = disk / DAY / "sub"
    for name in [*ODD, LATIN]:
        (folder / name).write_text(name, errors="surrogateescape")
    (folder / "large").write_bytes(large := os.urandom(3_000_000))
    (folder / ("deep/" + "long name " * 20)).write_text("long")
    (folder / "link").symlink_to("/etc/passwd")
    os.mkfifo(folder / "pipe")
    sent = get(store, "docs", DAY, "sub")
    assert sent.kind == "folder"
    found = _all(sent)
    assert found[""][0] == found["deep"][0] == "dir"
    for name in [*ODD, LATIN]:
        assert found[name] == ("file", os.fsencode(name)), name
    assert found["large"] == ("file", large)
    assert found["deep/" + "long name " * 20] == ("file", b"long")
    assert found["link"] == ("link", "/etc/passwd")
    assert found["pipe"][0] == "other"
    assert sent.not_sent() == []


def test_the_whole_snapshot(get, store):  # noqa: F811
    assert _all(get(store, "docs", DAY))["sub/deep/in.txt"] == ("file", b"x")


def test_a_second_name_of_a_file(get, store, disk, tar):  # noqa: F811
    (disk / DAY / "sub" / "one").write_text("twice")
    os.link(disk / DAY / "sub" / "one", disk / DAY / "sub" / "two")
    found = _all(get(store, "docs", DAY, "sub"))
    names = {"one", "two"}
    if tar == "tar":
        assert [found[n] for n in names] == [("file", b"twice")] * 2
    else:
        (kept,) = [n for n in names if found[n] == ("file", b"twice")]
        assert found[(names - {kept}).pop()] == ("same", kept)


@ROOTLESS
def test_what_the_login_may_not_read(get, store, disk, tar):  # noqa: F811
    folder = disk / DAY / "sub"
    (folder / "secret").write_text("x")
    (folder / "shut").mkdir()
    (folder / "after").write_text("y")
    for name in ("secret", "shut"):
        (folder / name).chmod(0)
    try:
        sent = get(store, "docs", DAY, "sub")
        found = _all(sent)
        assert found["after"] == ("file", b"y") and "secret" not in found
        assert dict(sent.not_sent())["secret"].endswith("Permission denied")
        assert "shut" in dict(sent.not_sent())
        for name in ("secret", "shut"):
            with pytest.raises(PermissionError):
                get(store, "docs", DAY, f"sub/{name}")
    finally:
        (folder / "shut").chmod(0o700)


def test_nothing_outside_the_snapshot_and_no_link(get, store, disk):  # noqa: F811
    (disk / DAY / "out").symlink_to(disk.parent)
    (disk / DAY / "file").symlink_to("/etc/passwd")
    os.mkfifo(disk / DAY / "pipe")
    for path in ("..", "../2026-12-25", "sub/../..", "out", "out/docs", "file", "none", "pipe"):
        with pytest.raises(NotInSnapshot):
            get(store, "docs", DAY, path)
    for snapshot in ("2026-12-23", "2026-12-01", "logs", ".."):
        with pytest.raises(NotInSnapshot):
            get(store, "docs", snapshot)


@pytest.mark.parametrize("script, why", [
    ("echo 'ssh: connect to host nas port 22: No route to host' >&2; exit 255", "No route"),
    ("exit 0", "closed too early"),
    ("sleep 30", "no answer within 0.3 seconds"),
])
def test_why_it_cannot_start(get, tmp_path, monkeypatch, script, why):
    _ssh(tmp_path, monkeypatch, script)
    started = time.monotonic()
    with pytest.raises(CannotLook, match=why):
        get("me@nas:/store", "docs", DAY, "a", timeout=5 if "sleep" not in script else 0.3)
    assert time.monotonic() - started < 5


#: An ssh that gives only so many bytes of what comes, and then breaks as given
CUT = 'for last; do :; done; sh -c "$last" | head -c {}; {}'


@pytest.mark.parametrize("ends", ["exit 255", "exit 0"])
@pytest.mark.parametrize("path, most", [("big", 100_000), ("sub", 100_000), ("sub", -5)])
def test_a_connection_that_breaks_is_never_taken_for_the_end(get, disk, tmp_path,  # noqa: F811
                                                             monkeypatch, path, most, ends):
    (disk / DAY / "big").write_bytes(os.urandom(500_000))
    (disk / DAY / "sub" / "big").write_bytes(os.urandom(500_000))
    _ssh(tmp_path, monkeypatch, CUT.format(most, ends))
    sent = get(f"me@nas:{disk.parent}", "docs", DAY, path)
    with pytest.raises(CannotLook):
        _all(sent) if path == "sub" else list(sent.contents())


def test_a_machine_that_goes_quiet_halfway(get, disk, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(remote_download, "STALL_LIMIT", 0.3)
    (disk / DAY / "big").write_bytes(os.urandom(500_000))
    _ssh(tmp_path, monkeypatch, CUT.format(100_000, "sleep 30"))
    sent = get(f"me@nas:{disk.parent}", "docs", DAY, "big")
    with pytest.raises(CannotLook, match="no answer within 0.3 seconds"):
        list(sent.contents())


# --- the web UI ----------------------------------------------------------------------


@pytest.fixture
def pages(app, client, store, disk):  # noqa: F811
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": "/nowhere", "dir_backup_remote": store,
        "tasks": [{"name": "docs", "dir_source": "/s"}]}))
    return client


URL = f"/snapshots/docs/remote/{DAY}/"


def test_a_file_downloads_as_it_is(pages, disk):  # noqa: F811
    (disk / DAY / 'a "b" é.pdf').write_bytes(b"%PDF")
    response = pages.get(f'{URL}download?path=a "b" é.pdf')
    assert response.data == b"%PDF" and response.mimetype == "application/pdf"
    assert response.headers["Content-Length"] == "4"
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert "a%20%22b%22%20%C3%A9.pdf" in response.headers["Content-Disposition"]
    (disk / DAY / "new\nline").write_text("x")
    assert pages.get(f"{URL}download?path=new%0Aline").data == b"x"


@ROOTLESS
def test_a_folder_downloads_as_a_zip_with_what_was_left_out(pages, disk, tar):  # noqa: F811
    folder = disk / DAY / "sub"
    (folder / LATIN).write_text("latin")
    (folder / "link").symlink_to("/etc")
    (folder / "secret").write_text("x")
    (folder / "secret").chmod(0)
    (folder / "one").write_text("twice")
    os.link(folder / "one", folder / "two")
    os.utime(folder / "one", (0, 0))
    response = pages.get(f"{URL}download?path=sub")
    assert response.headers["Content-Disposition"] == "attachment; filename=sub.zip"
    archive = zipfile.ZipFile(io.BytesIO(response.get_data()))
    response.close()
    assert archive.testzip() is None
    assert archive.read("sub/deep/in.txt") == b"x"
    assert archive.read("sub/caf\ufffd.txt") == b"latin"
    note = archive.read("sub/NOT-INCLUDED.txt").decode()
    assert "sub/link: a symbolic link, to /etc" in note
    assert "sub/secret: " in note and "Permission denied" in note
    assert ("the same file as" in note) == (tar == "busybox")


def test_the_whole_snapshot_has_the_name_of_the_task(pages):
    response = pages.get(f"{URL}download")
    assert f"docs-{DAY}.zip" in response.headers["Content-Disposition"]
    response.close()


def test_a_download_that_cannot_start_says_why_on_the_folder(pages, disk):  # noqa: F811
    response = pages.get(f"{URL}download?path=sub/<b>")
    assert response.status_code == 302 and response.location == f"{URL}?path=sub"
    html = pages.get(response.location).get_data(as_text=True)
    assert "is not on the remote store" in html and "<b>" not in html
    disk.parent.rename(disk.parent.with_name("off"))
    pages.get(f"{URL}download?path=sub")
    assert "cannot be opened there" in pages.get(URL).get_data(as_text=True)


def test_only_so_many_folders_at_a_time(pages, disk):  # noqa: F811
    for _ in range(snapshot_browser.MAX_ARCHIVES):
        assert snapshot_browser.try_archive()
    try:
        assert pages.get(f"{URL}download?path=sub").status_code == 302
        assert "being downloaded already" in pages.get(URL).get_data(as_text=True)
    finally:
        for _ in range(snapshot_browser.MAX_ARCHIVES):
            snapshot_browser.release_archive()
    again = pages.get(f"{URL}download?path=sub")
    assert again.status_code == 200
    again.close()


def test_what_no_address_can_name_is_shown_and_goes_with_its_folder(pages, disk):  # noqa: F811
    (disk / DAY / "sub" / LATIN).write_text("x")
    (disk / DAY / "sub" / "back\\slash").mkdir()
    html = pages.get(f"{URL}?path=sub&look=1").get_data(as_text=True)
    assert html.count("(only in the zip of the folder)") == 2
    assert "caf\ufffd.txt" in html and "path=sub/back" not in html


# --- as it is served -----------------------------------------------------------------


def test_a_download_that_breaks_off_is_not_whole_for_the_browser(disk, tmp_path):  # noqa: F811
    """With gunicorn, as in the image: a file misses bytes that were promised, and the zip misses
    the end that a chunked answer has."""
    (disk / DAY / "big").write_bytes(os.urandom(5_000_000))
    (disk / DAY / "sub" / "big").write_bytes(os.urandom(5_000_000))
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "ssh").write_text("#!/bin/sh\n" + CUT.format(3_000_000, "exit 255") + "\n")
    (tmp_path / "bin" / "ssh").chmod(0o755)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "backup_config.yml").write_text(yaml.dump({
        "dir_backup_local": "/nowhere", "dir_backup_remote": f"me@nas:{disk.parent}",
        "tasks": [{"name": "docs", "dir_source": "/s"}]}))
    (tmp_path / "served.py").write_text(f"""
from pathlib import Path
import web.setup_guard
from config.config import TestConfig
from web.app import create_app
web.setup_guard.is_setup_complete = lambda *a, **k: True
DATA = Path({str(tmp_path / 'data')!r})
class Served(TestConfig):
    DATA_ROOT = DATA
    CONFIG_PATH = DATA / "backup_config.yml"
    DB_PATH = DATA / "log.db"
    SSH_CONFIG_PATH = DATA / "ssh_config"
app = create_app(Served())
""")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    src = Path(__file__).parent.parent / "src"
    server = subprocess.Popen(
        [sys.executable, "-m", "gunicorn", "--bind", f"127.0.0.1:{port}", "--worker-class",
         "gthread", "--threads", "2", "served:app"], cwd=tmp_path, stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": f"{tmp_path}:{src}",
             "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"})
    try:
        for path in ("big", "sub"):
            answer = _ask(port, f"{URL}download?path={path}")
            assert answer.status == 200
            with pytest.raises(http.client.IncompleteRead):
                answer.read()
    finally:
        server.terminate()
        server.communicate(timeout=20)


def _ask(port: int, url: str) -> http.client.HTTPResponse:
    until = time.monotonic() + 20
    while True:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            connection.request("GET", url)
            return connection.getresponse()
        except ConnectionError:   # not started yet
            assert time.monotonic() < until
            time.sleep(0.1)
