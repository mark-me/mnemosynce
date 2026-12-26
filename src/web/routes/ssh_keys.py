"""SSH key management routes.

    GET  /ssh-keys/          — show existing keys and generation form
    POST /ssh-keys/generate  — generate a new ed25519 keypair
    POST /ssh-keys/delete    — delete an existing keypair
    POST /ssh-keys/hosts     — tie a key to hosts, or to every host
    POST /ssh-keys/remote-store/generate — make the remote store's key, for its host
    POST /ssh-keys/remote-store/tie      — tie that key to the store's host as it is now

Keys are stored in DATA_ROOT/ssh/. Each keypair is stored as:
    <name>          (private key, chmod 600)
    <name>.pub      (public key)

The private key never leaves the server. The public key is displayed
so the user can copy it to the remote host's authorized_keys.

A key can be tied to hosts (``config.key_hosts``): it is then offered only
to them, and a key tied to no host to every host. The remote store has a
section of its own: its key, ``remote-store``, made here and tied to the
store's host, or a mounted key, which is offered to the store first.
"""

import logging
import re
import subprocess

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from markupsafe import escape

from config import key_hosts
from web.auth import login_required
from web.i18n import _
from web.redirects import next_url
from web.ssh_keys import config_hosts, key_dir, list_keys, remote_store

logger = logging.getLogger(__name__)

bp = Blueprint("ssh_keys", __name__, url_prefix="/ssh-keys")


def _hosts(text: str) -> tuple[list[str], list[str]]:
    """The hosts in ``text``, separated by spaces or commas, and those that
    are not a host name or address."""
    given = [h for h in re.split(r"[\s,]+", text or "") if h]
    return ([h for h in given if key_hosts.valid_host(h)],
            [h for h in given if not key_hosts.valid_host(h)])


def _make_key(name: str, comment: str) -> str | None:
    """Make an ed25519 key ``name`` without a passphrase; the error, if any."""
    key_path = key_dir() / name
    result = subprocess.run(
        ["ssh-keygen", "-t", "ed25519", "-f", str(key_path), "-C", comment, "-N", "", "-q"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error("ssh-keygen failed: %s", result.stderr)
        return _("Key generation failed; the server log has the details.")
    # Ensure private key is readable only by owner
    key_path.chmod(0o600)
    return None


@bp.route("/")
@login_required
def index():
    return render_template("web/ssh_keys.html", keys=list_keys(), store=remote_store(),
                           known_hosts=config_hosts())


@bp.route("/generate", methods=["POST"])
@login_required
def generate():
    name = request.form.get("name", "").strip()

    if not name:
        flash(_("Key name is required."), "danger")
        return redirect(url_for("ssh_keys.index"))

    # Reject names with path separators or shell-unsafe characters
    if any(c in name for c in "/\\. \t\n"):
        flash(_("The name of a key must not contain spaces, dots or slashes."), "danger")
        return redirect(url_for("ssh_keys.index"))

    ssh_dir = key_dir()
    key_path = ssh_dir / name

    if key_path.exists() or (ssh_dir / f"{name}.pub").exists():
        flash(_("A key named '%(name)s' already exists. Delete it first.", name=escape(name)),
              "warning")
        return redirect(url_for("ssh_keys.index"))

    hosts, wrong = _hosts(request.form.get("hosts", ""))
    if wrong:
        flash(_("Not a host name or address: %(hosts)s.", hosts=escape(", ".join(wrong))), "danger")
        return redirect(next_url("ssh_keys.index"))

    comment = request.form.get("comment", f"backup-server/{name}").strip()
    if error := _make_key(name, comment):
        flash(error, "danger")
        return redirect(url_for("ssh_keys.index"))
    if hosts:
        key_hosts.tie(ssh_dir, name, hosts)

    # Regenerate ssh_config so the new key is offered to its hosts.
    key_hosts.write_ssh_config(key_dir())

    flash(_("Key '%(name)s' generated successfully.", name=escape(name)), "success")
    return redirect(next_url("ssh_keys.index"))


@bp.route("/delete", methods=["POST"])
@login_required
def delete():
    name = request.form.get("name", "").strip()
    if not name:
        flash(_("No key name provided."), "danger")
        return redirect(url_for("ssh_keys.index"))

    ssh_dir = key_dir()
    deleted = []
    for path in [ssh_dir / name, ssh_dir / f"{name}.pub"]:
        if path.exists():
            path.unlink()
            deleted.append(path.name)

    if deleted:
        ties = key_hosts.load(ssh_dir)
        if ties.pop(name, None) is not None:
            key_hosts.save(ssh_dir, ties)
        # Regenerate ssh_config so the deleted key is no longer offered.
        key_hosts.write_ssh_config(key_dir())
        flash(_("Deleted: %(files)s", files=escape(", ".join(deleted))), "success")
    else:
        flash(_("No files found for key '%(name)s'.", name=escape(name)), "warning")

    return redirect(next_url("ssh_keys.index"))


@bp.route("/hosts", methods=["POST"])
@login_required
def hosts():
    """Tie a key to the hosts given, separated by spaces or commas; none: the
    key is offered to every host."""
    # The name is looked up among the keys there are, never made into a path
    name = next((k["name"] for k in list_keys()
                 if k["name"] == request.form.get("name", "").strip()), None)
    if name is None:
        flash(_("There is no such key."), "warning")
        return redirect(next_url("ssh_keys.index"))
    given, wrong = _hosts(request.form.get("hosts", ""))
    if wrong:
        flash(_("Not a host name or address: %(hosts)s.", hosts=escape(", ".join(wrong))), "danger")
        return redirect(next_url("ssh_keys.index"))
    key_hosts.tie(key_dir(), name, given)
    key_hosts.write_ssh_config(key_dir())
    if given:
        flash(_("Key '%(name)s' is now offered to %(hosts)s only.",
                name=escape(name), hosts=escape(", ".join(given))), "success")
    else:
        flash(_("Key '%(name)s' is now offered to every host.", name=escape(name)), "success")
    return redirect(next_url("ssh_keys.index"))


@bp.route("/remote-store/generate", methods=["POST"])
@login_required
def remote_store_generate():
    """Make the remote store's key, tied to the store's host."""
    store = remote_store()
    if store["kind"] != "remote":
        flash(_("The remote store is not on another machine: it needs no key."), "warning")
        return redirect(next_url("ssh_keys.index"))
    if store["mounted"]:
        flash(_("A mounted key reaches the remote store; it is not replaced here."), "warning")
        return redirect(next_url("ssh_keys.index"))
    name = key_hosts.REMOTE_STORE_KEY
    if (key_dir() / name).exists() or (key_dir() / f"{name}.pub").exists():
        flash(_("A key named '%(name)s' already exists. Delete it first.", name=escape(name)),
              "warning")
        return redirect(next_url("ssh_keys.index"))
    if error := _make_key(name, f"mnemosynce/remote-store/{store['host']}"):
        flash(error, "danger")
        return redirect(next_url("ssh_keys.index"))
    key_hosts.tie(key_dir(), name, [store["host"]])
    key_hosts.write_ssh_config(key_dir())
    flash(_("Key made for the remote store %(host)s: install it with the store's "
            "password, then test it.", host=escape(store["host"])), "success")
    return redirect(next_url("ssh_keys.index"))


@bp.route("/remote-store/tie", methods=["POST"])
@login_required
def remote_store_tie():
    """Tie the remote store's key to the store's host as the configuration
    has it now, such as after the store moved to another machine."""
    store = remote_store()
    if store["kind"] != "remote" or not store["key"]:
        flash(_("There is no key of a remote store to offer."), "warning")
        return redirect(next_url("ssh_keys.index"))
    key_hosts.tie(key_dir(), key_hosts.REMOTE_STORE_KEY, [store["host"]])
    key_hosts.write_ssh_config(key_dir())
    flash(_("The remote store's key is now offered to %(host)s.", host=escape(store["host"])),
          "success")
    return redirect(next_url("ssh_keys.index"))
