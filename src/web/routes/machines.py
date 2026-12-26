"""The Machines page: every other machine with its key, its host key and its tests.

    GET  /machines/     — the machines, a new one, and the keys no machine uses
    POST /machines/key  — make a key for a host, tied to it

The rest of what the page does goes to the routes that the setup wizard uses too: ``/ssh-keys/``
for the other changes to a key, and ``/connections/`` for what happens on the machine.
"""

import logging

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from markupsafe import escape

from backup_server.remote import is_host
from config import key_hosts
from web.auth import login_required
from web.config_file import read_file
from web.i18n import _
from web.machines import machines, other_keys
from web.redirects import next_endpoint
from web.ssh_keys import config_hosts, key_dir, key_name, list_keys, make_key, remote_store

logger = logging.getLogger(__name__)
bp = Blueprint("machines", __name__, url_prefix="/machines")

# Files in the folder of the keys that a key must not get the name of
_NOT_A_KEY = {"known_hosts", "ssh_config", key_hosts.REMOTE_STORE_KEY}


@bp.route("/")
@login_required
def index():
    """The page. It contacts no machine: that waits for a button."""
    app = current_app._get_current_object()
    found = machines(app)
    return render_template("web/machines.html", machines=found, other_keys=other_keys(found),
                           known_hosts=config_hosts(), readable=not read_file(app).error)


def _free_name(host: str) -> str:
    """A name for the key of ``host`` that no key has yet."""
    folder = key_dir()
    name = base = key_name(host)
    number = 1
    while name in _NOT_A_KEY or (folder / name).exists() or (folder / f"{name}.pub").exists():
        number += 1
        name = f"{base}-{number}"
    return name


@bp.route("/key", methods=["POST"])
@login_required
def make():
    """Make a key for the posted host and tie it to that host: ``remote-store`` for the remote
    store, and one with the name of the host for any other machine. The setup wizard names its step
    in ``?next=``."""
    page = next_endpoint("machines.index")
    host = request.form.get("host", "").strip()
    if not host:
        flash(_("Host is required."), "danger")
        return redirect(url_for(page))
    if not (is_host(host) and key_hosts.valid_host(host)):
        flash(_("Not a host name or address: %(hosts)s.", hosts=escape(host)), "danger")
        return redirect(url_for(page))

    card = redirect(url_for(page, _anchor=f"machine-{host}"))
    if any(host in key["hosts"] for key in list_keys()):
        flash(_("There is a key for %(host)s already.", host=escape(host)), "warning")
        return card
    store = remote_store()
    if store["kind"] == "remote" and store["host"] == host:
        name, comment = key_hosts.REMOTE_STORE_KEY, f"mnemosynce/remote-store/{host}"
        if store["mounted"]:
            flash(_("A mounted key reaches the remote store; it is not replaced here."), "warning")
            return card
        if (key_dir() / name).exists() or (key_dir() / f"{name}.pub").exists():
            flash(_("A key named '%(name)s' already exists. Delete it first.", name=name),
                  "warning")
            return card
    else:
        name = _free_name(host)
        comment = f"mnemosynce/{name}"
    if error := make_key(name, comment):
        flash(error, "danger")
        return card
    key_hosts.tie(key_dir(), name, [host])
    key_hosts.write_ssh_config(key_dir())
    logger.info("Made the key '%s' for %s", name, host)
    flash(_("Key '%(name)s' made for %(host)s: install it there, then test it.",
            name=name, host=escape(host)), "success")
    return card
