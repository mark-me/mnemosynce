"""The Machines page (#354): per machine its key, its host key and its tests, from what is on this
server. What its buttons do is in ``test_connections.py`` and ``test_connections_in_browser.py``.
"""

import html
import re
import shutil

import pytest
import yaml

from config import key_hosts
from tests.other_machine import HOST_KEY
from web.machines import machines, other_keys
from web.setup_state import get_setup_status, mark_connection_tested, mark_setup_complete

needs_ssh_keygen = pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="needs ssh-keygen")
STORE = "backup@nas:/volume1"


@pytest.fixture
def server(app, monkeypatch):
    """The configuration, the keys and the trusted hosts of this server, to set in a test."""
    monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", ())

    class Server:
        folder = app.config["SSH_KEY_DIR"]

        def config(self, store=STORE, **sources):
            app.config["CONFIG_PATH"].write_text(yaml.dump({
                "dir_backup_local": "/backups", "dir_backup_remote": store,
                "tasks": [{"name": n, "dir_source": s} for n, s in sources.items()]}))

        def key(self, name, *hosts, private=True):
            (self.folder / f"{name}.pub").write_text(f"ssh-ed25519 AAAA{name} test\n")
            if private:
                (self.folder / name).write_text("private")
            if hosts:
                key_hosts.tie(self.folder, name, list(hosts))

        def mount(self, tmp_path):
            path = tmp_path / "id_ed25519_backup"
            path.write_text("private")
            monkeypatch.setattr(key_hosts, "MOUNTED_KEYS", (path,))
            return str(path)

        def trust(self, *hosts):
            (self.folder / "known_hosts").write_text(
                "".join(f"{host} {HOST_KEY}\n" for host in hosts))

        def machines(self):
            with app.test_request_context():
                return {m["host"]: m for m in machines(app)}

        def others(self):
            with app.test_request_context():
                return [k["name"] for k in other_keys(machines(app))]

        def tested(self, login):
            with app.app_context():
                mark_connection_tested(login)

    assert app.config["DATA_ROOT"] / "ssh" == Server.folder
    server = Server()
    server.config(photos="me@laptop:/home/me/photos")
    return server


def _names(machine) -> list[str]:
    return [key["name"] for key in machine["offered"]]


# --- which machines there are ---------------------------------------------------------------


def test_a_machine_is_a_host_and_the_store_comes_first(server):
    server.config(photos="me@laptop:/photos", music="me@laptop:/music", mail="root@laptop:/mail",
                  dumps="me@nas:/dumps", here="/srv/files")
    found = server.machines()
    assert list(found) == ["nas", "laptop"]
    assert (found["nas"]["store"], found["nas"]["tasks"]) == (True, ["dumps"])
    assert (found["laptop"]["store"], found["laptop"]["tasks"]) \
        == (False, ["photos", "music", "mail"])
    assert [login["target"] for login in found["nas"]["logins"]] == ["backup@nas", "me@nas"]
    assert [login["target"] for login in found["laptop"]["logins"]] == ["me@laptop", "root@laptop"]


def test_a_folder_on_this_server_is_no_machine(server, client):
    server.config(store="/mnt/usb", files="/srv/files")
    assert server.machines() == {}
    assert "Nothing in your configuration is on another machine" \
        in client.get("/machines/").get_data(as_text=True)


def test_a_host_with_a_key_shows_before_its_task_is_there(server):
    server.key("attic", "attic")
    server.key("laptop", "laptop", "10.0.0.7")
    found = server.machines()
    # The other address of a machine that has a card is no machine of its own
    assert list(found) == ["nas", "laptop", "attic"]
    assert found["attic"]["logins"] == [] and found["laptop"]["logins"]


def test_a_configuration_that_cannot_be_used_is_told(app, client, server):
    app.config["CONFIG_PATH"].write_text("tasks: [unclosed\n")
    page = client.get("/machines/").get_data(as_text=True)
    assert "The configuration cannot be used" in page
    assert "Nothing in your configuration" not in page


# --- the key --------------------------------------------------------------------------------


def test_the_key_of_the_host_goes_before_one_for_every_host(server):
    server.key("a-spare")
    assert _names(server.machines()["laptop"]) == ["a-spare"]
    server.key("laptop")                     # named after it, and for every host too
    assert _names(server.machines()["laptop"]) == ["laptop"]
    server.key("tied", "laptop")
    assert _names(server.machines()["laptop"]) == ["tied"]
    assert not server.machines()["laptop"]["can_make_key"]
    assert server.others() == ["laptop"]     # a-spare is what nas gets


def test_a_key_without_its_private_part_is_none(server):
    server.key("laptop", "laptop", private=False)
    assert not server.machines()["laptop"]["has_key"]


def test_a_mounted_key_is_that_of_the_store_and_of_what_has_no_other(server, tmp_path):
    path = server.mount(tmp_path)
    found = server.machines()
    assert [found[h]["mounted"] for h in ("nas", "laptop")] == [[path], [path]]
    assert [found[h]["can_make_key"] for h in ("nas", "laptop")] == [False, True]
    server.key("laptop")
    found = server.machines()
    assert (_names(found["nas"]), found["nas"]["mounted"]) == ([], [path])
    assert (_names(found["laptop"]), found["laptop"]["mounted"]) == (["laptop"], [])


def test_the_stores_key_stays_with_the_store_when_that_moves(server):
    server.key("remote-store", "old-nas")
    found = server.machines()
    assert found["nas"]["moved"] and not found["nas"]["has_key"]
    assert not found["nas"]["can_make_key"]
    assert "old-nas" not in found
    assert server.others() == ["remote-store"]       # where it can be deleted
    server.key("remote-store", "nas")
    assert not server.machines()["nas"]["moved"]


# --- how far it is --------------------------------------------------------------------------


@needs_ssh_keygen
def test_a_machine_is_ready_once_each_login_passed(server):
    server.config(photos="me@laptop:/photos", mail="root@laptop:/mail")
    server.key("laptop", "laptop")
    server.tested("me@laptop")
    server.trust("laptop")
    laptop = server.machines()["laptop"]
    assert (laptop["has_key"], laptop["trusted"], laptop["tested"], laptop["ready"]) \
        == (True, True, False, False)
    server.tested("root@laptop")
    assert server.machines()["laptop"]["ready"]
    server.trust("nas")
    assert not server.machines()["laptop"]["ready"]


def _card(client, host) -> str:
    page = client.get("/machines/").get_data(as_text=True)
    card = page[page.rindex("<details", 0, page.index(f'id="machine-{host}"')):]
    return card[:card.index("</details>")]


def _says(card) -> list[str]:
    summary = card[:card.index("</summary>")]
    return re.findall(r'<span class="badge [^>]*?(?<!hidden)>([^<]+)</span>', summary)


@needs_ssh_keygen
def test_the_card_names_what_is_missing_and_folds_when_nothing_is(server, client):
    assert _says(_card(client, "laptop")) == ["No key", "Host key not trusted", "Not tested"]
    assert re.search(r"<details[^>]* open>", _card(client, "laptop"))
    server.key("laptop", "laptop")
    server.trust("laptop")
    assert _says(_card(client, "laptop")) == ["Not tested"]
    server.tested("me@laptop")
    assert _says(_card(client, "laptop")) == ["Ready"]
    assert not re.search(r"<details[^>]* open>", _card(client, "laptop"))
    assert 'data-action="trust"' not in _card(client, "laptop")


def test_opening_the_page_contacts_no_machine(server, client, pc):
    server.key("laptop", "laptop")
    server.trust("laptop")
    assert client.get("/machines/").status_code == 200
    assert not any(pc.calls(program) for program in ("ping", "ssh", "ssh-keyscan", "sshpass"))


# --- making a key ---------------------------------------------------------------------------


@needs_ssh_keygen
@pytest.mark.parametrize("host, name", [
    ("laptop", "laptop"), ("pc.home.example", "pc-home-example"), ("10.0.0.7", "10-0-0-7"),
    ("known_hosts", "known_hosts-2"), ("remote-store", "remote-store-2")])
def test_a_key_is_named_after_its_host_and_tied_to_it(server, client, host, name):
    answer = client.post("/machines/key", data={"host": host})
    assert answer.location == f"/machines/#machine-{host}"       # back to its card, opened
    assert (server.folder / name).stat().st_mode & 0o777 == 0o600
    assert key_hosts.load(server.folder) == {name: [host]}
    assert f"Host {host}\n" in (server.folder / "ssh_config").read_text()
    assert f'id="machine-{host}"' in client.get("/machines/").get_data(as_text=True)


@needs_ssh_keygen
def test_a_key_of_that_name_is_kept(server, client):
    server.key("laptop")
    before = (server.folder / "laptop.pub").read_text()
    client.post("/machines/key", data={"host": "laptop"})
    assert (server.folder / "laptop.pub").read_text() == before
    assert key_hosts.load(server.folder) == {"laptop-2": ["laptop"]}


@pytest.mark.parametrize("host, says", [
    ("", "Host is required."), ("-oProxyCommand=x", "Not a host name or address"),
    ("a b", "Not a host name or address"), ("<b>", "Not a host name or address"),
    ("nas", "A key named 'remote-store' already exists"),
    ("laptop", "There is a key for laptop already")])
def test_a_key_that_cannot_be_made_is_refused(server, client, host, says):
    server.key("remote-store", "old-nas")
    server.key("mine", "laptop")
    before = sorted(p.name for p in server.folder.iterdir())
    client.post("/machines/key", data={"host": host})
    assert says in html.unescape(client.get("/machines/").get_data(as_text=True))
    assert sorted(p.name for p in server.folder.iterdir()) == before


# --- the old addresses ----------------------------------------------------------------------


@pytest.mark.parametrize("old", ["/ssh-keys/", "/connections/"])
def test_the_old_addresses_lead_to_the_page(client, old):
    assert client.get(old).location == "/machines/"


@pytest.mark.parametrize("old", ["/setup/ssh-keys", "/setup/connections"])
def test_the_old_steps_of_the_wizard_lead_to_the_one_for_the_machines(client, old):
    assert client.get(old).location == "/setup/machines"


# --- in the setup wizard --------------------------------------------------------------------

STEP = "?next=setup.step_machines"


@needs_ssh_keygen
def test_what_a_form_does_comes_back_to_the_wizard(server, client):
    page = client.get("/setup/machines").get_data(as_text=True)
    assert f'action="/machines/key{STEP}"' in page
    made = client.post(f"/machines/key{STEP}", data={"host": "laptop"})
    assert made.location == "/setup/machines#machine-laptop"
    assert client.post(f"/machines/key{STEP}", data={"host": ""}).location == "/setup/machines"
    page = client.get("/setup/machines").get_data(as_text=True)
    for action, data in (("hosts", {"name": "laptop", "hosts": "laptop"}),
                         ("delete", {"name": "laptop"})):
        assert f'action="/ssh-keys/{action}{STEP}"' in page
        assert client.post(f"/ssh-keys/{action}{STEP}", data=data).location == "/setup/machines"
    server.key("remote-store", "old-nas")
    tie = f"/ssh-keys/remote-store/tie{STEP}"
    assert f'action="{tie}"' in client.get("/setup/machines").get_data(as_text=True)
    assert client.post(tie).location == "/setup/machines"


@needs_ssh_keygen
def test_the_wizard_goes_on_once_every_machine_is_ready(server, client):
    def way_on():
        page = client.get("/setup/machines").get_data(as_text=True)
        link = re.search(r'<a href="(\S+)" id="next-btn" class="([^"]+)">\s*([^<]+?)\s*<', page)
        return link[1], "btn-primary" in link[2], link[3], bool(
            re.search(r'id="all-ready">', page))

    server.key("spare")
    server.trust("nas", "laptop")
    server.tested("me@laptop")
    assert way_on() == ("/setup/schedule", False, "Skip for now", False)
    server.tested("backup@nas")
    assert way_on() == ("/setup/schedule", True, "Next", True)


def test_the_wizard_shows_the_machines_of_the_configuration_only(server, client):
    server.key("attic", "attic")
    page = client.get("/setup/machines").get_data(as_text=True)
    assert re.findall(r'id="machine-([^"]+)"', page) == ["nas", "laptop"]


@needs_ssh_keygen
@pytest.mark.parametrize("key, tested, step", [
    (False, (), "machines"), (True, (), "machines"), (True, ("me@laptop",), "machines"),
    (False, ("me@laptop", "backup@nas"), "machines"),
    (True, ("me@laptop", "backup@nas"), "schedule")])
def test_an_installation_halfway_goes_on_where_it_was(server, client, key, tested, step):
    if key:
        server.key("spare")
    for login in tested:
        server.tested(login)
    assert client.get("/setup/").location == f"/setup/{step}"


# --- in the setup checklist (#367) -----------------------------------------------------------


@needs_ssh_keygen
def test_a_mounted_key_counts_in_the_checklist_and_the_wizard(app, server, client, tmp_path):
    server.config(photos="/srv/photos")
    server.trust("nas")
    server.tested("backup@nas")
    # Without any key it is missing
    assert client.get("/setup/").location == "/setup/machines"
    with app.app_context():
        assert not get_setup_status(app)["ssh_key"]
        mark_setup_complete()
    page = client.get("/dashboard/").get_data(as_text=True)
    assert "Go to the machines" in page and _badge(page) == "bg-warning text-dark"

    server.mount(tmp_path)
    with app.app_context():
        assert get_setup_status(app)["ssh_key"] and get_setup_status(app)["machines"]
    page = client.get("/dashboard/").get_data(as_text=True)      # the schedule is still missing
    assert "Go to the machines" not in page and _badge(page) == "bg-success"
    assert server.machines()["nas"]["ready"]


def _badge(page) -> str:
    """The colour of the SSH key in the checklist on the dashboard."""
    return re.search(r'<span class="badge ([^"]+)">(?:(?!</span>).)*SSH Key', page, re.S)[1]


def test_a_setup_with_a_mounted_key_goes_past_the_machines(server, client, tmp_path):
    server.mount(tmp_path)
    server.config(photos="/srv/photos")
    server.tested("backup@nas")
    assert client.get("/setup/").location == "/setup/schedule"
