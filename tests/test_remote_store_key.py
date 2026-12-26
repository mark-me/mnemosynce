"""The remote store's key in the web UI (#111), and each key for its hosts (#112)."""

import html
import shutil
import subprocess

import pytest
import yaml

from config import key_hosts

STORE = "backup@nas:/volume1/backups"


def _key(ssh_dir, name):
    (ssh_dir / name).write_text("private")
    (ssh_dir / f"{name}.pub").write_text(f"ssh-ed25519 AAAA{name} test")
    return ssh_dir / name


@pytest.fixture()
def no_mounted(monkeypatch):
    monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", ())


@pytest.fixture()
def mounted(tmp_path, monkeypatch):
    path = tmp_path / "mounted" / "id_ed25519_backup"
    path.parent.mkdir()
    path.write_text("private")
    monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", (path,))
    return path


def _offered(config, host) -> list[str]:
    """The keys ssh offers to ``host`` with this config, in order, as ssh
    itself reads the config."""
    if not shutil.which("ssh"):
        pytest.skip("ssh is not installed")
    out = subprocess.run(["ssh", "-G", "-F", str(config), f"me@{host}"],
                         capture_output=True, text=True, check=True).stdout
    return [line.split(" ", 1)[1] for line in out.splitlines() if line.startswith("identityfile ")]


# --- ssh_config ---------------------------------------------------------------------


def test_without_ties_every_key_goes_to_every_host_as_before(tmp_path, no_mounted):
    a, b = _key(tmp_path, "a"), _key(tmp_path, "b")
    key_hosts.write_ssh_config(tmp_path)
    text = (tmp_path / "ssh_config").read_text()
    assert text.startswith("Host *\n")
    assert _offered(tmp_path / "ssh_config", "anywhere") == [str(a), str(b)]


def test_a_host_gets_its_own_keys_first_and_never_another_hosts(tmp_path, no_mounted):
    keys = {name: _key(tmp_path, name) for name in ("desktop", "laptop", "spare")}
    key_hosts.tie(tmp_path, "desktop", ["desktop"])
    key_hosts.tie(tmp_path, "laptop", ["laptop", "10.0.0.7"])
    key_hosts.write_ssh_config(tmp_path)
    config = tmp_path / "ssh_config"
    assert _offered(config, "desktop") == [str(keys["desktop"]), str(keys["spare"])]
    assert _offered(config, "10.0.0.7") == [str(keys["laptop"]), str(keys["spare"])]
    assert _offered(config, "other") == [str(keys["spare"])]


def test_a_mounted_key_goes_first_to_the_store_and_to_every_host(tmp_path, mounted):
    store, spare = _key(tmp_path, key_hosts.REMOTE_STORE_KEY), _key(tmp_path, "spare")
    key_hosts.tie(tmp_path, key_hosts.REMOTE_STORE_KEY, ["nas"])
    key_hosts.write_ssh_config(tmp_path)
    config = tmp_path / "ssh_config"
    assert _offered(config, "nas") == [str(mounted), str(store), str(spare)]
    assert _offered(config, "desktop") == [str(spare), str(mounted)]


def test_a_ties_file_that_cannot_be_read_ties_nothing(tmp_path):
    (tmp_path / key_hosts.FILE).write_text("{not json")
    assert key_hosts.load(tmp_path) == {}
    (tmp_path / key_hosts.FILE).write_text('{"a": ["ok", "no spaces", "*"], "b": "x"}')
    assert key_hosts.load(tmp_path) == {"a": ["ok"]}


def test_a_key_tied_to_no_host_leaves_the_file(tmp_path):
    key_hosts.tie(tmp_path, "a", ["x"])
    key_hosts.tie(tmp_path, "a", [])
    assert key_hosts.load(tmp_path) == {}


# --- the Machines page ---------------------------------------------------------------


@pytest.fixture()
def ssh_dir(app, no_mounted):
    raw = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    raw["dir_backup_remote"] = STORE
    raw["tasks"] = [{"name": "docs", "dir_source": "jan@desktop:/home/jan"}]
    app.config["CONFIG_PATH"].write_text(yaml.dump(raw))
    return app.config["SSH_KEY_DIR"]


def _page(client) -> str:
    return html.unescape(client.get("/machines/").get_data(as_text=True))


def test_the_store_without_a_key_offers_to_make_one(client, ssh_dir):
    page = _page(client)
    assert "backup@nas" in page and "/volume1/backups" in page
    assert "Make a key for it" in page
    assert 'action="/machines/key"' in page and 'name="host" value="nas"' in page


@pytest.mark.parametrize("address", ["/ssh-keys/remote-store/generate", "/machines/key"])
def test_a_key_made_for_the_store_is_tied_to_its_host(client, ssh_dir, address):
    if not shutil.which("ssh-keygen"):
        pytest.skip("ssh-keygen is not installed")
    client.post(address, data={"host": "nas"})
    assert (ssh_dir / "remote-store").exists()
    assert key_hosts.load(ssh_dir) == {"remote-store": ["nas"]}
    assert "Host nas\n" in (ssh_dir / "ssh_config").read_text()
    store = _page(client).split('id="machine-nas"')[1].split('id="machine-desktop"')[0]
    assert "Make a key for it" not in store and "Install the key" in store
    assert 'data-key="ssh-ed25519 ' in store


def test_a_mounted_key_is_shown_and_not_replaced(client, ssh_dir, mounted):
    page = _page(client)
    assert "Mounted" in page and str(mounted) in page
    store = page.split('id="machine-nas"')[1].split('id="machine-desktop"')[0]
    assert "Make a key for it" not in store
    client.post("/ssh-keys/remote-store/generate")
    client.post("/machines/key", data={"host": "nas"})
    assert not (ssh_dir / "remote-store").exists()


def test_a_local_store_needs_no_key(app, client, ssh_dir):
    raw = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    raw["dir_backup_remote"] = "/mnt/usb/backups"
    app.config["CONFIG_PATH"].write_text(yaml.dump(raw))
    page = _page(client)
    assert 'id="machine-desktop"' in page and page.count("<details") == 2    # and the new key's


def test_a_store_that_moved_is_offered_its_key_again(app, client, ssh_dir):
    _key(ssh_dir, "remote-store")
    key_hosts.tie(ssh_dir, "remote-store", ["old-nas"])
    page = _page(client)
    assert "is not offered to nas" in page
    client.post("/ssh-keys/remote-store/tie")
    assert key_hosts.load(ssh_dir) == {"remote-store": ["nas"]}


def test_a_key_is_tied_to_hosts_and_back_to_every_host(client, ssh_dir):
    _key(ssh_dir, "desktop")
    client.post("/ssh-keys/hosts", data={"name": "desktop", "hosts": "desktop, 10.0.0.7"})
    assert key_hosts.load(ssh_dir) == {"desktop": ["10.0.0.7", "desktop"]}
    assert 'value="10.0.0.7 desktop"' in _page(client)
    client.post("/ssh-keys/hosts", data={"name": "desktop", "hosts": ""})
    assert key_hosts.load(ssh_dir) == {}
    assert "Host desktop" not in (ssh_dir / "ssh_config").read_text()


def test_a_wrong_host_or_key_is_refused(client, ssh_dir):
    _key(ssh_dir, "desktop")
    client.post("/ssh-keys/hosts", data={"name": "desktop", "hosts": "ok bad;host"})
    client.post("/ssh-keys/hosts", data={"name": "../etc/passwd", "hosts": "x"})
    assert key_hosts.load(ssh_dir) == {}


def test_a_key_made_for_hosts_and_deleted_leaves_no_tie(client, ssh_dir):
    if not shutil.which("ssh-keygen"):
        pytest.skip("ssh-keygen is not installed")
    client.post("/ssh-keys/generate", data={"name": "desktop", "hosts": "desktop"})
    assert key_hosts.load(ssh_dir) == {"desktop": ["desktop"]}
    client.post("/ssh-keys/delete", data={"name": "desktop"})
    assert key_hosts.load(ssh_dir) == {}


def test_the_wizard_offers_the_store_section(client, ssh_dir, monkeypatch):
    monkeypatch.setattr("web.routes.setup_wizard.get_setup_status", _status)
    page = html.unescape(client.get("/setup/ssh-keys").get_data(as_text=True))
    assert 'id="remote-store-key"' in page
    assert 'action="/ssh-keys/remote-store/generate?next=setup.step_ssh_keys"' in page


def test_the_wizard_installs_each_hosts_own_key(client, ssh_dir, monkeypatch):
    monkeypatch.setattr("web.routes.setup_wizard.get_setup_status", _status)
    _key(ssh_dir, "a-spare")
    _key(ssh_dir, "remote-store")
    key_hosts.tie(ssh_dir, "remote-store", ["nas"])
    page = html.unescape(client.get("/setup/connections").get_data(as_text=True))
    assert 'data-key="ssh-ed25519 AAAAremote-store test"' in page   # for nas
    assert 'data-key="ssh-ed25519 AAAAa-spare test"' in page        # for desktop
    assert "Installs the key <code>remote-store</code>" in page


def _status(app):
    return {"has_remote_sources": True, "config": True, "stores": True, "tasks": True,
            "ssh_key": True, "connection": False, "schedule": False, "complete": False,
            "untested_hosts": []}
