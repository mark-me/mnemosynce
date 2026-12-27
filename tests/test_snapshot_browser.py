"""Browse a snapshot, and download from it (#102)."""

import io
import os
import re
import threading
import zipfile

import pytest
import yaml

from web import snapshot_browser as browser

ROOTLESS = pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")


@pytest.fixture(autouse=True)
def archive_places(monkeypatch):
    """Every test starts with all places for an archive free."""
    monkeypatch.setattr(browser, "_archives", threading.BoundedSemaphore(browser.MAX_ARCHIVES))


@pytest.fixture
def store(app, tmp_path):
    """A local store with the task photos: two snapshots, a run in progress,
    and a folder that is not a task."""
    root = tmp_path / "store"
    task = root / "photos"
    old, new = task / "2026-12-17", task / "2026-12-18"
    (old / "sub").mkdir(parents=True)
    (old / "sub" / "old.txt").write_text("old")
    (new / "sub" / "deeper").mkdir(parents=True)
    (new / "empty").mkdir()
    (new / "a.txt").write_text("alpha")
    (new / "sub" / "b.txt").write_text("bravo")
    (new / "sub" / "deeper" / "c.txt").write_text("charlie")
    (new / "big.bin").write_bytes(os.urandom(3 * 1024 * 1024))
    (new / "link").symlink_to("/etc/passwd")
    (new / "linkdir").symlink_to("../2026-12-17")
    (new / "locked.txt").write_text("secret")
    os.chmod(new / "locked.txt", 0)
    (task / ".in-progress-2026-12-19").mkdir()
    (task / "notes.log").write_text("not a snapshot")
    (root / "other" / "2026-12-18").mkdir(parents=True)
    (root / "other" / "2026-12-18" / "x.txt").write_text("not a task")
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "dir_backup_local": str(root), "dir_backup_remote": "/r",
        "tasks": [{"name": "photos", "dir_source": "/s"}, {"name": "docs", "dir_source": "/d"}],
    }))
    yield task
    os.chmod(new / "locked.txt", 0o600)


def _zip(response) -> zipfile.ZipFile:
    """The archive of a response, which is closed then, as a server closes it."""
    try:
        return zipfile.ZipFile(io.BytesIO(response.get_data()))
    finally:
        response.close()


# --- picking a task and a snapshot --------------------------------------------------


def test_the_tasks_are_listed_with_their_snapshots(client, store):
    html = client.get("/snapshots/").get_data(as_text=True)
    assert "2 snapshots, newest 2026-12-18" in html
    assert "docs" in html and "No snapshots yet" in html
    assert ">other<" not in html


def test_a_task_lists_its_snapshots_newest_first_and_only_those(client, store):
    html = client.get("/snapshots/photos/").get_data(as_text=True)
    assert html.index("2026-12-18") < html.index("2026-12-17")
    assert ".in-progress-" not in html and "notes.log" not in html


def test_only_tasks_of_the_configuration_can_be_browsed(client, store):
    assert client.get("/snapshots/other/").status_code == 404
    assert client.get("/snapshots/other/2026-12-18/").status_code == 404
    assert client.get("/snapshots/other/2026-12-18/download?path=x.txt").status_code == 404


def test_the_snapshots_need_a_login(app, client, store):
    app.config["APP_ENV"] = "production"
    for url in ("/snapshots/", "/snapshots/photos/2026-12-18/",
                "/snapshots/photos/2026-12-18/download?path=a.txt"):
        assert client.get(url).status_code == 302, url


# --- walking the folders ------------------------------------------------------------


def test_a_folder_lists_folders_first_with_links_shown_not_followed(client, store):
    html = client.get("/snapshots/photos/2026-12-18/").get_data(as_text=True)
    table = html[html.index('id="entries"'):]
    names = re.findall(r'<i class="bi bi-[\w-]+ [^"]*me-1" '
                       r'aria-hidden="true"></i>(?:<a [^>]*>)?([^<\n]+)', table)
    assert names == ["empty", "sub", "a.txt", "big.bin", "link", "linkdir", "locked.txt"]
    assert "→ /etc/passwd (a link, not followed)" in html
    assert "→ ../2026-12-17 (a link, not followed)" in html
    assert "3.1 MB" in html


@ROOTLESS
def test_a_file_that_cannot_be_read_is_shown_marked(client, store):
    html = client.get("/snapshots/photos/2026-12-18/").get_data(as_text=True)
    assert "Cannot be read" in html


def test_a_subfolder_has_a_path_bar(client, store):
    html = client.get("/snapshots/photos/2026-12-18/?path=sub/deeper").get_data(as_text=True)
    assert "c.txt" in html
    assert 'href="/snapshots/photos/2026-12-18/?path=sub"' in html
    assert 'aria-current="page">deeper<' in html


@pytest.mark.parametrize("snapshot, path", [
    ("2026-12-18", ".."),
    ("2026-12-18", "../2026-12-17"),
    ("2026-12-18", "sub/../.."),
    ("2026-12-18", "sub/./b.txt"),
    ("2026-12-18", "sub//b.txt"),
    ("2026-12-18", "linkdir"),
    ("2026-12-18", "linkdir/sub"),
    ("2026-12-18", "a.txt/x"),
    ("2026-12-18", "..\\2026-12-17"),
    ("2026-12-18", "nothing"),
    ("..", ""),
    (".in-progress-2026-12-19", ""),
    ("2026-12-20", ""),
])
def test_no_path_leads_outside_the_snapshot(client, store, snapshot, path):
    for route in ("", "download"):
        url = f"/snapshots/photos/{snapshot}/{route}"
        assert client.get(url, query_string={"path": path}).status_code == 404, (url, path)


def test_resolve_refuses_names_that_leave_the_folder(store):
    for path in ("..", "/etc", "a/../..", "a\x00b", ""):
        if path:
            with pytest.raises(browser.NotInSnapshot):
                browser.split_path(path)
    assert browser.split_path("") == []
    place, _ = browser.resolve(store, "2026-12-18", "sub/b.txt")
    assert place == store / "2026-12-18" / "sub" / "b.txt"


def test_a_large_folder_shows_its_first_entries(client, store, monkeypatch):
    monkeypatch.setattr("backup_server.snapshot_entries.MAX_ENTRIES", 2)
    html = client.get("/snapshots/photos/2026-12-18/").get_data(as_text=True)
    assert "The first 2 of 7 files and folders" in html


# --- downloading --------------------------------------------------------------------


def test_a_file_downloads_as_it_is(client, store):
    response = client.get("/snapshots/photos/2026-12-18/download?path=sub/b.txt")
    assert response.status_code == 200
    assert response.data == b"bravo"
    response.close()
    assert response.headers["Content-Disposition"] == "attachment; filename=b.txt"


def test_a_link_does_not_download(client, store):
    assert client.get("/snapshots/photos/2026-12-18/download?path=link").status_code == 404


@ROOTLESS
def test_a_file_that_cannot_be_read_does_not_download(client, store):
    assert client.get("/snapshots/photos/2026-12-18/download?path=locked.txt").status_code == 403


def test_a_folder_downloads_as_a_zip(client, store):
    response = client.get("/snapshots/photos/2026-12-18/download?path=sub")
    assert response.headers["Content-Disposition"] == "attachment; filename=sub.zip"
    archive = _zip(response)
    assert archive.read("sub/b.txt") == b"bravo"
    assert archive.read("sub/deeper/c.txt") == b"charlie"
    assert "sub/NOT-INCLUDED.txt" not in archive.namelist()


def test_a_whole_snapshot_downloads_with_what_was_left_out(client, store):
    response = client.get("/snapshots/photos/2026-12-18/download")
    assert response.headers["Content-Disposition"] == \
        "attachment; filename=photos-2026-12-18.zip"
    archive = _zip(response)
    root = "photos-2026-12-18"
    assert archive.read(f"{root}/a.txt") == b"alpha"
    assert archive.read(f"{root}/big.bin") == (store / "2026-12-18" / "big.bin").read_bytes()
    assert f"{root}/empty/" in archive.namelist()
    assert f"{root}/link" not in archive.namelist()
    assert not [n for n in archive.namelist() if "old.txt" in n]  # linkdir is not followed
    note = archive.read(f"{root}/NOT-INCLUDED.txt").decode()
    assert f"{root}/link: a symbolic link, to /etc/passwd" in note
    assert f"{root}/linkdir: a symbolic link, to ../2026-12-17" in note
    if os.geteuid() != 0:
        assert f"{root}/locked.txt: Permission denied" in note


def test_names_that_are_no_text_or_no_header(client, store):
    """A name that is not UTF-8, such as of an old camera or Windows, and one with a line break:
    the folder shows, and downloads with all that is in it."""
    folder = store / "2026-12-18" / "日本"
    folder.mkdir()
    (folder / os.fsdecode(b"caf\xe9.txt")).write_text("latin")
    (folder / os.fsdecode(b"dir\xff")).mkdir()
    (folder / "new\nline").write_text("x")
    html = client.get("/snapshots/photos/2026-12-18/?path=日本").get_data(as_text=True)
    assert "caf\ufffd.txt" in html and html.count("(only in the zip of the folder)") == 2
    response = client.get("/snapshots/photos/2026-12-18/download?path=日本")
    assert response.headers["Content-Disposition"].isascii()
    assert "filename*=UTF-8''%E6%97%A5%E6%9C%AC.zip" in response.headers["Content-Disposition"]
    assert _zip(response).read("日本/caf\ufffd.txt") == b"latin"
    response = client.get("/snapshots/photos/2026-12-18/download?path=日本/new%0Aline")
    assert response.data == b"x" and "new_line" in response.headers["Content-Disposition"]
    response.close()


def test_the_zip_is_sent_while_it_is_written(store):
    chunks = list(browser.zip_stream(store / "2026-12-18", "x"))
    assert len([c for c in chunks if c]) > 3  # big.bin goes in chunks of 1 MiB
    zipfile.ZipFile(io.BytesIO(b"".join(chunks))).testzip()


def test_only_a_few_folders_download_at_once(client, store):
    taken = [browser.try_archive() for _ in range(browser.MAX_ARCHIVES)]
    try:
        assert all(taken)
        response = client.get("/snapshots/photos/2026-12-18/download?path=sub")
        response.close()
        assert response.status_code == 429
        assert client.get("/snapshots/photos/2026-12-18/download?path=a.txt").status_code == 200
    finally:
        for _ in taken:
            browser.release_archive()


def test_a_download_gives_its_place_back_also_when_broken_off(client, store):
    for _ in range(browser.MAX_ARCHIVES + 1):
        response = client.get("/snapshots/photos/2026-12-18/download", buffered=False)
        next(response.response)
        response.close()
    assert browser.try_archive()
    browser.release_archive()


# --- links to it --------------------------------------------------------------------


def test_the_dashboard_leads_to_a_tasks_snapshots(client, store):
    html = client.get("/dashboard/").get_data(as_text=True)
    assert 'href="/snapshots/photos/"' in html
