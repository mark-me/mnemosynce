"""Connection testing routes."""

import logging
import re
import shlex
import smtplib
import subprocess
from email.message import EmailMessage
from pathlib import Path

from flask import Blueprint, current_app, jsonify, render_template, request

from backup_server.mail_server import MailServer
from backup_server.notify import Notification, Notifier, find_notifier
from web.auth import login_required
from web.i18n import _
from web.mail import email_sender, find_configured_server, notify_settings, server_label
from web.messages import stored
from web.setup_state import connection_targets, mark_connection_tested, tested_hosts


def _ssh_config_args() -> list[str]:
    """Return [-F, <path>] args if the persisted ssh_config exists, else []."""
    ssh_config = Path(current_app.config["DATA_ROOT"]) / "ssh" / "ssh_config"
    return ["-F", str(ssh_config)] if ssh_config.exists() else []

logger = logging.getLogger(__name__)
bp = Blueprint("connections", __name__, url_prefix="/connections")

# A remote spec pasted into the path field: user@host:path, where user and
# host hold no slash, so a directory such as /data/a@b:c is not one
_PASTED_SPEC_RE = re.compile(r"^[^@/\s]+@[^:/\s]+:(.*)$")

# A user or a host, as the configuration takes them, and not with a dash in
# front, which ssh, ssh-keyscan and ping would read as an option
_LOGIN_PART_RE = re.compile(r"[^-@/\s][^@/\s]*")


def _login_problem(host: str, user: str | None = None) -> str | None:
    """Why *host*, or *user* when it is given, cannot be used in a command;
    None when they can."""
    if user is not None and not _LOGIN_PART_RE.fullmatch(user):
        return _("'%(name)s' is not a user name: it cannot start with a dash, or have a "
                 "space, / or @ in it.", name=user)
    if not _LOGIN_PART_RE.fullmatch(host):
        return _("'%(name)s' is not the name or address of a machine: it cannot start with a "
                 "dash, or have a space, / or @ in it.", name=host)
    return None


def _test_ssh(user: str, host: str, path: str) -> dict:
    """Test SSH connectivity to a remote host and optionally a directory path.

    This pings the host, verifies SSH login for the given user, and, when a
    path is provided, confirms that the directory exists on the host. SSH
    decides: a host that does not answer ping, such as Windows with its default
    firewall, passes when SSH works; the ping step then shows as a warning.

    Args:
        user (str): Username to use when connecting via SSH.
        host (str): Hostname or IP address of the remote machine.
        path (str): Optional directory path on the remote host to verify.

    Returns:
        dict: A result dictionary with overall ``success`` and a ``steps`` list
        describing each individual connectivity check.
    """
    steps: list[dict] = []

    ping_ok = _add_ping_step(steps, host)
    ssh_ok = _add_ssh_login_step(steps, user, host, ping_ok)
    if not ssh_ok:
        return {"success": False, "steps": steps}

    if path:
        dir_ok = _add_remote_dir_step(steps, user, host, path)
        return {"success": dir_ok, "steps": steps}

    return {"success": True, "steps": steps}


def _add_ping_step(steps: list[dict], host: str) -> bool:
    """Run a ping check to the host and append the result to steps.

    This sends a single ICMP echo request and records whether the host
    responded. No answer is a warning, not a failure: SSH decides.
    """
    result = subprocess.run(
        ["ping", "-c", "1", "-W", "3", host],
        capture_output=True,
        text=True,
    )
    ping_ok = result.returncode == 0
    steps.append(
        {
            "label": _("Ping %(host)s", host=host),
            "ok": ping_ok,
            "warning": not ping_ok,
            "detail": "" if ping_ok else _("No answer (SSH may still work)"),
        }
    )
    return ping_ok


def _add_ssh_login_step(steps: list[dict], user: str, host: str, ping_ok: bool = True) -> bool:
    """Attempt SSH login to the host and append the result to steps.

    This runs a non-interactive SSH command to verify credentials and
    connectivity, recording a human-readable outcome for the login step.
    When the host did not answer ping either, the detail says so: then it is
    most likely off or not on the network.
    """
    result = subprocess.run(
        [
            "ssh", *_ssh_config_args(), "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
            f"{user}@{host}", "exit",
        ],
        capture_output=True,
        text=True,
    )
    ssh_ok = result.returncode == 0
    detail = "" if ssh_ok else result.stderr.strip() or _("SSH login failed")
    if not ssh_ok and not ping_ok:
        detail = _("No answer to ping and no SSH connection: %(error)s", error=detail)
    steps.append(
        {
            "label": _("SSH login as %(user)s@%(host)s", user=user, host=host),
            "ok": ssh_ok,
            "detail": detail,
        }
    )
    return ssh_ok


def _add_remote_dir_step(steps: list[dict], user: str, host: str, path: str) -> bool:
    """Check that a directory exists on the remote host and append the result.

    This runs a remote ``test -d`` command over SSH and records whether the
    target directory is present, adding a human-readable step entry.
    """
    result = subprocess.run(
        [
            "ssh",
            *_ssh_config_args(),
            "-q",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=5",
            f"{user}@{host}",
            f"test -d {shlex.quote(path)}",
        ],
        capture_output=True,
        text=True,
    )
    dir_ok = result.returncode == 0
    steps.append(
        {
            "label": _("Folder %(path)s", path=path),
            "ok": dir_ok,
            "detail": _("exists") if dir_ok
            else _("Not found: make the folder on that machine first"),
            # For the button that makes it
            "missing_dir": None if dir_ok else path,
        }
    )
    return dir_ok


def _test_email(server: MailServer, sender: str, recipient: str) -> dict:
    """Send a test message through the mail server that is set, step by step.

    It connects to the server with its encryption, logs in where the server
    is used with a login, and sends a short
    message to *recipient* that names the server, recording each step.

    Args:
        server: The mail server, from the environment.
        sender: The From address: ``email_sender`` of the configuration.
        recipient: The address that should receive the test message.

    Returns:
        dict: ``success``, and ``steps``: each step with ``label``, ``ok`` and ``detail``.
    """
    steps: list[dict] = []
    label = _("Connect to %(server)s", server=stored(server.label))
    try:
        smtp = server.connect(timeout=10)
    except (OSError, smtplib.SMTPException) as exc:
        logger.warning("Could not connect to the mail server %s: %s", server.label, exc)
        steps.append({
            "label": label,
            "ok": False,
            "detail": _("No connection: check SMTP_HOST, SMTP_PORT and SMTP_SECURITY, and that "
                        "this server can reach the mail server.") if server.security == "none"
            else _("No encrypted connection: check SMTP_HOST, SMTP_PORT and SMTP_SECURITY, and "
                   "that this server can reach the mail server."),
        })
        return {"success": False, "steps": steps}
    except Exception:
        return _failed(steps, label)
    steps.append({"label": label, "ok": True, "detail": ""})

    with smtp:
        if server.user:
            label = _("Log in as %(user)s", user=server.user)
            try:
                server.log_in(smtp)
            except smtplib.SMTPAuthenticationError:
                steps.append({"label": label, "ok": False, "detail": _login_hint(server)})
                return {"success": False, "steps": steps}
            except Exception:
                return _failed(steps, label)
            steps.append({"label": label, "ok": True, "detail": ""})

        label = _("Send test email to %(address)s", address=recipient)
        try:
            msg = EmailMessage()
            msg["From"] = sender
            msg["To"] = recipient
            msg["Subject"] = "Mnemosynce — connection test"
            msg.set_content(
                "This is a test email from your Mnemosynce web UI.\n\n"
                f"It was sent through {server.label}, the mail server the reports go through.\n"
            )
            smtp.sendmail(sender, [recipient], msg.as_string())
        except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused) as exc:
            if server.user:
                return _failed(steps, label)
            logger.warning("The mail server %s refused the test email: %s", server.label, exc)
            steps.append({
                "label": label,
                "ok": False,
                "detail": _("The mail server refused the message: it may need a login, or not "
                            "take mail from this machine, from email_sender or for this "
                            "recipient."),
            })
            return {"success": False, "steps": steps}
        except Exception:
            return _failed(steps, label)
        steps.append({"label": label, "ok": True, "detail": ""})
    return {"success": True, "steps": steps}


def _login_hint(server: MailServer) -> str:
    """What to check when the mail server refuses the login."""
    if server.host == "smtp.gmail.com":
        return _("Logging in failed: check email_sender and the Gmail app password.")
    return _("Logging in failed: check SMTP_USER and SMTP_PASSWORD.")


def _failed(steps: list[dict], label: str) -> dict:
    """Record a step that failed in an unexpected way. The exception text can
    carry server responses and internals; it goes to the log, the browser
    gets a fixed message."""
    logger.exception("Sending the test email failed at: %s", label)
    steps.append({
        "label": label,
        "ok": False,
        "detail": _("Sending the test email failed; the server log has the details."),
    })
    return {"success": False, "steps": steps}


@bp.route("/")
@login_required
def index():
    """Render the connections test page for SSH and email checks.

    This view serves the HTML UI where users can trigger connection tests
    and see step-by-step results for SSH and SMTP connectivity. The remote
    hosts in the config are listed, each with whether it passed its test.
    """
    app = current_app._get_current_object()
    return render_template(
        "web/connections.html",
        targets=connection_targets(app),
        mail_server=server_label(app),
        **notifications(app),
    )


def notifications(app) -> dict:
    """What the Notifications card shows: ``notifier``, the service as a person
    reads it, and ``notifier_problem``, what is wrong with its settings; both
    None when notifications are off."""
    notifier, problem = find_notifier(notify_settings(app))
    return {"notifier": notifier.label if notifier else None,
            "notifier_problem": stored(problem) or None}


@bp.route("/ssh", methods=["POST"])
@login_required
def test_ssh():
    """Handle an AJAX request to run SSH connection tests and return JSON.

    This validates the incoming payload, runs ping/login/path checks against
    the requested host, and responds with a structured success flag and steps.
    ``tested`` tells whether the host counts as tested afterwards: by this
    test or an earlier one, from any browser.
    """
    data = request.get_json(silent=True) or {}
    user = data.get("user", "").strip()
    host = data.get("host", "").strip()
    path = data.get("path", "").strip()
    # Strip a user@host: prefix pasted into the path field (a full remote
    # spec like jan@pibackup:/some/dir). Only a prefix of that form: a
    # directory whose name holds @ and : is tested as it is.
    if m := _PASTED_SPEC_RE.match(path):
        path = m.group(1)
    if not user or not host:
        return jsonify({"success": False, "steps": [],
                        "error": _("User and Host are required.")}), 400
    if problem := _login_problem(host, user):
        return jsonify({"success": False, "steps": [], "error": problem}), 400
    result = _test_ssh(user, host, path)
    if result.get("success"):
        try:
            mark_connection_tested(f"{user}@{host}")
        except OSError:
            logger.exception("Cannot store the connection test result")
            result.setdefault("steps", []).append({
                "label": _("Save result"),
                "ok": False,
                "detail": _("The test passed, but the result could not be saved; "
                            "the server log has the details."),
            })
    result["tested"] = f"{user}@{host}" in tested_hosts(current_app._get_current_object())
    return jsonify(result)


@bp.route("/trust-host-key", methods=["POST"])
@login_required
def trust_host_key():
    """Scan a remote host's public key and append it to known_hosts.

    This runs ssh-keyscan against the given host and writes the result into
    DATA_ROOT/ssh/known_hosts so that subsequent SSH connections from the
    container can proceed without a host-key verification prompt.

    Returns JSON with ``success`` (bool), ``host`` (str), and ``detail`` (str).
    """
    data = request.get_json(silent=True) or {}
    host = data.get("host", "").strip()
    if not host:
        return jsonify({"success": False, "detail": _("Host is required.")}), 400
    if problem := _login_problem(host):
        return jsonify({"success": False, "detail": problem}), 400

    ssh_dir = Path(current_app.config["DATA_ROOT"]) / "ssh"
    ssh_dir.mkdir(parents=True, exist_ok=True)
    known_hosts = ssh_dir / "known_hosts"

    # Check whether a key for this host is already trusted.
    if known_hosts.exists():
        check = subprocess.run(
            ["ssh-keygen", "-F", host, "-f", str(known_hosts)],
            capture_output=True,
            text=True,
        )
        if check.returncode == 0:
            return jsonify({
                "success": True,
                "host": host,
                "detail": _("The host key of '%(host)s' is trusted already.", host=host),
            })

    result = subprocess.run(
        ["ssh-keyscan", "-H", "-T", "5", host],
        capture_output=True,
        text=True,
    )

    scanned_keys = result.stdout.strip()
    if not scanned_keys:
        # stderr can carry internals of this server or the remote one: log it,
        # and show a fixed message.
        logger.error("ssh-keyscan found no key for '%s': %s", host, result.stderr.strip())
        return jsonify({
            "success": False,
            "host": host,
            "detail": _("No host key found for '%(host)s': check the name, and that the "
                        "machine is on and SSH runs there. The server log has the details.",
                        host=host),
        })

    try:
        with open(known_hosts, "a", encoding="utf-8") as f:
            f.write(scanned_keys + "\n")
    except OSError as exc:
        logger.error("Failed to write known_hosts at %s: %s", known_hosts, exc)
        return jsonify({
            "success": False,
            "host": host,
            "detail": _("Could not write the trusted host keys file; "
                        "the server log has the details."),
        })

    logger.info("Trusted host key for '%s' written to %s", host, known_hosts)
    return jsonify({
        "success": True,
        "host": host,
        "detail": _("The host key of '%(host)s' is trusted from now on.", host=host),
    })


# Adds the key in $1 to those that may log in, once, on a line of its own: a last line without
# a line end gets one first, or the key would become part of the one before it. Run with sh, as
# the login's own shell can be another; as one line, which csh needs between quotes.
_ADD_KEY = (
    'f=~/.ssh/authorized_keys; mkdir -p ~/.ssh && chmod 700 ~/.ssh && '
    '{ grep -qxF -e "$1" "$f" 2>/dev/null || '
    '{ { [ -z "$(tail -c 1 "$f" 2>/dev/null)" ] || echo >> "$f"; } && '
    'printf "%s\\n" "$1" >> "$f"; }; } && chmod 600 "$f"'
)


@bp.route("/copy-key", methods=["POST"])
@login_required
def copy_key():
    """Copy the server's public SSH key to a remote host via ssh-copy-id.

    Expects JSON with ``user``, ``host``, and ``key`` (the public key text).
    Uses the persisted ssh_config so the known_hosts file is honoured.

    Returns JSON with ``success`` (bool) and ``detail`` (str).
    """
    data = request.get_json(silent=True) or {}
    user = data.get("user", "").strip()
    host = data.get("host", "").strip()
    key_text = data.get("key", "").strip()
    password = data.get("password", "").strip()

    if not user or not host or not key_text:
        return jsonify({"success": False,
                        "detail": _("User, host and key are required.")}), 400
    if problem := _login_problem(host, user):
        return jsonify({"success": False, "detail": problem}), 400
    if not password:
        detail = _("Password is required to install the key for the first time.")
        return jsonify({"success": False, "detail": detail}), 400

    ssh_dir = Path(current_app.config["DATA_ROOT"]) / "ssh"
    known_hosts = ssh_dir / "known_hosts"

    if not known_hosts.exists():
        return jsonify({
            "success": False,
            "detail": _("Host '%(host)s' is not yet trusted. Use 'Trust host key' first.",
                        host=host),
        })
    check = subprocess.run(
        ["ssh-keygen", "-F", host, "-f", str(known_hosts)],
        capture_output=True,
    )
    if check.returncode != 0:
        return jsonify({
            "success": False,
            "detail": _("Host '%(host)s' is not yet trusted. Use 'Trust host key' first.",
                        host=host),
        })

    ssh_opts = [
        "-o", f"UserKnownHostsFile={known_hosts}",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "BatchMode=no",
    ]
    remote_cmd = f"sh -c {shlex.quote(_ADD_KEY)} sh {shlex.quote(key_text)}"

    import os
    env = {**os.environ, "SSHPASS": password}
    try:
        result = subprocess.run(
            ["sshpass", "-e", "ssh", *ssh_opts, f"{user}@{host}", remote_cmd],
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return jsonify({"success": False,
                        "detail": _("Connecting to %(host)s took too long", host=host)})
    except FileNotFoundError:
        return jsonify({"success": False,
                        "detail": _("sshpass is not installed in the container.")})
    finally:
        password = ""  # don't keep it in memory longer than needed

    if result.returncode == 0:
        logger.info("Copied public key to %s@%s", user, host)
        detail = _("Public key added to %(user)s@%(host)s:~/.ssh/authorized_keys.",
                   user=user, host=host)
        return jsonify({"success": True, "detail": detail})
    else:
        detail = result.stderr.strip() or result.stdout.strip() or _("Failed to copy key")
        logger.error("Key copy failed for %s@%s: %s", user, host, detail)
        return jsonify({"success": False, "detail": detail})


@bp.route("/create-dir", methods=["POST"])
@login_required
def create_dir():
    """Create a directory on a remote host via SSH mkdir -p.

    Expects JSON with ``user``, ``host``, and ``path``.
    Returns JSON with ``success`` (bool) and ``detail`` (str).
    """
    data = request.get_json(silent=True) or {}
    user = data.get("user", "").strip()
    host = data.get("host", "").strip()
    path = data.get("path", "").strip()

    if not user or not host or not path:
        return jsonify({"success": False,
                        "detail": _("User, host and folder are required.")}), 400
    if problem := _login_problem(host, user):
        return jsonify({"success": False, "detail": problem}), 400

    ssh_opts = [*_ssh_config_args(), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]

    try:
        result = subprocess.run(
            ["ssh", *ssh_opts, f"{user}@{host}", f"mkdir -p {shlex.quote(path)}"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        return jsonify({"success": False,
                        "detail": _("Connecting to %(host)s took too long", host=host)})

    if result.returncode == 0:
        logger.info("Created directory %s on %s@%s", path, user, host)
        return jsonify({"success": True,
                        "detail": _("Created %(path)s on %(host)s.", path=path, host=host)})
    else:
        detail = result.stderr.strip() or _("The folder could not be made")
        logger.error("mkdir failed for %s@%s:%s: %s", user, host, path, detail)
        return jsonify({"success": False, "detail": detail})


@bp.route("/email", methods=["POST"])
@login_required
def test_email():
    """Handle an AJAX request to send a test email, and return JSON.

    The email goes through the mail server the environment sets (see
    ``backup_server.mail_server``), from ``email_sender``, to the posted
    ``recipient`` or else to the sender, with the result of each step.
    """
    data = request.get_json(silent=True) or {}
    app = current_app._get_current_object()
    sender = email_sender(app)
    recipient = data.get("recipient", "").strip() or sender
    if not sender:
        return jsonify(
            {"success": False, "steps": [],
             "error": _("Set email_sender in the configuration first.")}
        ), 400
    server, problem = find_configured_server(app, sender)
    if problem:
        return jsonify({"success": False, "steps": [], "error": problem}), 400
    result = _test_email(server, sender, recipient)
    return jsonify(result)


@bp.route("/notification", methods=["POST"])
@login_required
def test_notification():
    """Handle an AJAX request to send a test notification, and return JSON.

    It goes through the service the environment sets (see
    ``backup_server.notify``), with the result.
    """
    notifier, problem = find_notifier(notify_settings(current_app._get_current_object()))
    if notifier is None:
        return jsonify({"success": False, "steps": [], "error": stored(problem) or _(
            "Notifications are off: set the environment variables NOTIFY_SERVICE and "
            "NOTIFY_URL.")}), 400
    return jsonify(_test_notification(notifier))


def _test_notification(notifier: Notifier) -> dict:
    """Send a test notification.

    Returns:
        dict: ``success``, and ``steps``: the one step, as ``_test_email`` gives them.
    """
    problem = notifier.send(Notification(
        "test", "Mnemosynce: test notification",
        ("Notifications work. You get one when something needs a look.",), problem=False))
    if problem:
        logger.warning("No test notification through %s: %s", notifier.label, problem)
    return {"success": problem is None, "steps": [{
        "label": _("Send a test notification through %(service)s", service=notifier.label),
        "ok": problem is None,
        "detail": stored(problem),
    }]}
