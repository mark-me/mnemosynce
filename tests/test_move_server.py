"""Moving to another server (#110): the encrypted export, and its import."""

import html
import io
import json
import os
import sqlite3
import stat
import tarfile

import pytest
import yaml

from backup_server import export_file
from backup_server.export_file import ExportError
from config import key_hosts
from web import config_history, runs, transfer

PASSWORD = "correct horse battery"
CONFIG = yaml.dump({"dir_backup_local": "/backups", "dir_backup_remote": "backup@nas:/b",
                    "email_sender": "a@x", "email_report": "a@x",
                    "tasks": [{"name": "photos", "dir_source": "jan@pc:/photos"}]})


@pytest.fixture(autouse=True)
def quick_scrypt(monkeypatch):
    """scrypt as an export makes it takes 128 MiB and a moment: lighter here,
    but for the test that uses the real one."""
    monkeypatch.setattr(export_file, "_KDF", {"name": "scrypt", "n": 2**10, "r": 8, "p": 1})


@pytest.fixture(autouse=True)
def no_mounted(monkeypatch):
    monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", ())


def _server(root):
    """A data folder as a server has it."""
    root.mkdir(parents=True, exist_ok=True)
    ssh = root / "ssh"
    ssh.mkdir(exist_ok=True)
    config = root / "backup_config.yml"
    config_history.write_config(config, CONFIG, "editor")
    for name in ("pc", "remote-store"):
        (ssh / name).write_text(f"private {name}")
        (ssh / name).chmod(0o600)
        (ssh / f"{name}.pub").write_text(f"ssh-ed25519 AAAA{name}")
    (ssh / "known_hosts").write_text("|1|pc ssh-ed25519 AAAApc\n|1|nas ssh-ed25519 AAAAnas\n")
    key_hosts.tie(ssh, "remote-store", ["nas"])
    db = root / "log.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE task_run (id INTEGER PRIMARY KEY, task TEXT)")
    conn.executemany("INSERT INTO task_run (task) VALUES (?)", [("photos",)] * 3)
    conn.commit()
    conn.close()
    return config, ssh, db


def _export(root, version="0.11.0", password=PASSWORD) -> bytes:
    config, ssh, db = _server(root)
    return export_file.encrypt(export_file.collect(config, ssh, db, version),
                               export_file.make_key(password))


# --- the file -----------------------------------------------------------------------


def test_an_export_holds_the_server_and_says_what_it_holds(tmp_path):
    blob = _export(tmp_path / "old")
    assert blob.startswith(b"MNEMOSYNCE-EXPORT\n")
    assert b"private pc" not in blob and b"photos" not in blob       # encrypted
    payload = export_file.unpack(export_file.decrypt(blob, PASSWORD, "0.11.0"))
    assert set(payload.files) >= {"backup_config.yml", "log.db", "ssh/pc", "ssh/pc.pub",
                                  "ssh/remote-store", "ssh/known_hosts", "ssh/key_hosts.json"}
    manifest = payload.manifest
    assert manifest["tasks"] == ["photos"] and manifest["keys"] == ["pc", "remote-store"]
    assert (manifest["host_keys"], manifest["runs"], manifest["config_versions"]) == (2, 3, 1)


def test_the_real_key_derivation(tmp_path, monkeypatch):
    monkeypatch.setattr(export_file, "_KDF", {"name": "scrypt", "n": 2**17, "r": 8, "p": 1})
    blob = _export(tmp_path / "old")
    header, _, _ = export_file.read_header(blob)
    assert header["kdf"] == {"name": "scrypt", "n": 2**17, "r": 8, "p": 1}
    assert export_file.unpack(export_file.decrypt(blob, PASSWORD, "0.11.0")).manifest["keys"]


def test_a_short_password_is_refused(tmp_path):
    with pytest.raises(ExportError, match="at least 10 characters"):
        _export(tmp_path / "old", password="short")


def test_a_wrong_password_a_damaged_file_and_not_an_export_are_refused(tmp_path):
    blob = _export(tmp_path / "old")
    with pytest.raises(ExportError, match="password is not the one"):
        export_file.decrypt(blob, "the wrong password", "0.11.0")
    damaged = blob[:-20] + bytes(b ^ 1 for b in blob[-20:])
    with pytest.raises(ExportError, match="password is not the one|damaged"):
        export_file.decrypt(damaged, PASSWORD, "0.11.0")
    with pytest.raises(ExportError, match="not a Mnemosynce export"):
        export_file.decrypt(b"PK\x03\x04 a zip", PASSWORD, "0.11.0")
    with pytest.raises(ExportError, match="not a Mnemosynce export"):
        export_file.decrypt(blob[:30], PASSWORD, "0.11.0")


def test_a_changed_header_does_not_decrypt(tmp_path):
    blob = _export(tmp_path / "old", version="0.12.0")
    forged = blob.replace(b'"version": "0.12.0"', b'"version": "0.10.0"', 1)
    with pytest.raises(ExportError, match="password is not the one"):
        export_file.decrypt(forged, PASSWORD, "0.11.0")


def test_an_export_of_a_newer_version_is_refused_with_both_versions(tmp_path):
    blob = _export(tmp_path / "old", version="0.12.0")
    with pytest.raises(ExportError, match=r"Mnemosynce 0\.12\.0, newer than this one \(0\.11\.0\)"):
        export_file.decrypt(blob, PASSWORD, "0.11.0")
    assert export_file.decrypt(blob, PASSWORD, "0.12.1")                   # older to newer: fine
    assert export_file.decrypt(blob, PASSWORD, "dev")                      # a checkout: no refusal
    assert export_file.newer("1.0.0", "0.11.0+dev.3.abcd") is True


def test_a_header_asking_for_too_much_memory_is_refused(tmp_path):
    blob = _export(tmp_path / "old")
    heavy = blob.replace(b'"n": 1024', b'"n": 1073741824', 1)
    with pytest.raises(ExportError, match="damaged"):
        export_file.decrypt(heavy, PASSWORD, "0.11.0")


def test_only_the_names_an_export_holds_are_read(tmp_path):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        def add(name, data=b"x", kind=tarfile.REGTYPE):
            info = tarfile.TarInfo(name)
            info.size, info.type = len(data), kind
            if kind == tarfile.SYMTYPE:
                info.linkname, info.size = "/etc/passwd", 0
            tar.addfile(info, io.BytesIO(data) if kind == tarfile.REGTYPE else None)
        add("manifest.json", b'{"tasks": []}')
        add("../escape")
        add("ssh/../../escape")
        add("ssh/a.key.pub")
        add("ssh/link", kind=tarfile.SYMTYPE)
        add("ssh/good", b"private")
    payload = export_file.unpack(out.getvalue())
    assert set(payload.files) == {"ssh/good"}


# --- the import ---------------------------------------------------------------------


def test_an_import_puts_the_other_server_in_place(tmp_path):
    payload = export_file.unpack(export_file.decrypt(_export(tmp_path / "old"), PASSWORD, "0.11.0"))
    new = tmp_path / "new"
    (new / "ssh").mkdir(parents=True)
    config, ssh, db = new / "backup_config.yml", new / "ssh", new / "log.db"
    (ssh / "known_hosts").write_text("|1|other ssh-ed25519 AAAAother\n")
    (ssh / "own").write_text("private own")
    (ssh / "own.pub").write_text("ssh-ed25519 AAAAown")
    config_history.write_config(config, "tasks: []\n", "setup")

    transfer.apply(payload, config, ssh, db)

    assert config.read_text() == CONFIG
    assert (ssh / "pc").read_text() == "private pc"
    assert stat.S_IMODE(os.stat(ssh / "pc").st_mode) == 0o600
    assert (ssh / "own").exists()                                     # its own key stays
    known = (ssh / "known_hosts").read_text().splitlines()
    assert known == ["|1|other ssh-ed25519 AAAAother", "|1|pc ssh-ed25519 AAAApc",
                     "|1|nas ssh-ed25519 AAAAnas"]
    assert key_hosts.load(ssh) == {"remote-store": ["nas"]}
    assert "Host nas\n" in (ssh / "ssh_config").read_text()
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM task_run").fetchone()[0] == 3
    versions = config_history.versions(config)
    # Newest first: the import, the one it replaced, the other server's own
    assert [v["source"] for v in versions] == ["import", "setup", "editor"]
    assert config_history.read_version(config, versions[1]["id"]) == "tasks: []\n"


# --- the pages ----------------------------------------------------------------------


@pytest.fixture()
def server(app):
    root = app.config["DATA_ROOT"]
    app.config["CONFIG_PATH"].write_text(CONFIG)
    return root


def test_the_export_downloads_and_opens(client, server):
    response = client.post("/transfer/export",
                           data={"password": PASSWORD, "password_again": PASSWORD})
    assert response.status_code == 200
    assert response.headers["Content-Disposition"].startswith('attachment; filename="mnemosynce-')
    payload = export_file.unpack(export_file.decrypt(response.data, PASSWORD, "99.0.0"))
    assert payload.manifest["tasks"] == ["photos"]


def test_two_different_passwords_are_refused(client, server):
    response = client.post("/transfer/export",
                           data={"password": PASSWORD, "password_again": PASSWORD + "!"})
    assert response.status_code == 302
    assert "not the same" in html.unescape(client.get("/transfer/").get_data(as_text=True))


def _upload(client, blob, password=PASSWORD):
    return client.post("/transfer/import", data={
        "file": (io.BytesIO(blob), "mnemosynce.export"), "password": password},
        content_type="multipart/form-data")


def test_an_import_shows_what_it_holds_then_puts_it_in_place(app, client, server, tmp_path):
    blob = _export(tmp_path / "old", version="0.1.0")
    response = _upload(client, blob)
    review = response.headers["Location"]
    assert review.startswith("/transfer/import/")
    held = list((server / ".import").iterdir())
    assert len(held) == 1 and stat.S_IMODE(held[0].stat().st_mode) == 0o600
    page = html.unescape(client.get(review).get_data(as_text=True))
    assert "photos" in page and "pc, remote-store" in page and "3 task runs" in page
    assert "This server has a configuration." in page

    done = html.unescape(client.post(review).get_data(as_text=True))
    assert "Imported" in done and "SECRET_KEY" in done
    assert 'href="/machines/"' in done or 'href="/setup/machines"' in done
    assert (app.config["SSH_KEY_DIR"] / "pc").exists()
    assert list((server / ".import").iterdir()) == []
    assert client.get(review).status_code == 404                     # not twice


def test_a_wrong_password_on_upload_says_so(client, server, tmp_path):
    response = _upload(client, _export(tmp_path / "old", version="0.1.0"),
                       password="not the password")
    assert response.headers["Location"].endswith("/transfer/#import")
    page = html.unescape(client.get("/transfer/").get_data(as_text=True))
    assert "The password is not the one this export was made with" in page


def test_an_import_waits_for_a_run_and_can_be_cancelled(client, server, tmp_path, monkeypatch):
    review = _upload(client, _export(tmp_path / "old", version="0.1.0")).headers["Location"]
    monkeypatch.setattr(runs, "is_run_active", lambda: True)
    client.post(review)
    assert not (server / "ssh" / "pc").exists()
    client.post(f"{review}/cancel")
    assert client.get(review).status_code == 404


def test_an_unknown_import_is_not_found(client, server):
    assert client.get("/transfer/import/not-a-token").status_code == 404
    assert client.get("/transfer/import/" + "a" * 32).status_code == 404


def test_the_wizard_offers_an_import_on_a_new_server(app, client):
    app.config["CONFIG_PATH"].unlink()
    page = client.get("/setup/stores").get_data(as_text=True)
    assert 'id="import-choice"' in page and 'href="/transfer/#import"' in page


def test_an_expired_import_is_dropped(app, server, tmp_path):
    token = transfer.hold(server, b"archive")
    path = server / ".import" / token
    old = path.stat().st_mtime - 7200
    os.utime(path, (old, old))
    assert transfer.held(server, token) is None and not path.exists()


def test_the_manifest_is_json(tmp_path):
    config, ssh, db = _server(tmp_path / "s")
    payload = export_file.collect(config, ssh, db, "0.11.0")
    assert json.loads(json.dumps(payload.manifest)) == payload.manifest
