"""Email through a server without a login, such as a relay in the network (#198)."""

import socketserver
import threading

import pytest
import yaml

from backup_server.mail_server import MailServer, find_mail_server, mail_server
from web.routes.schedule import _check_mail

RELAY = {"SMTP_HOST": "relay.lan", "SMTP_LOGIN": "none"}


# --- the settings -------------------------------------------------------------------


@pytest.mark.parametrize("env, port, security, label", [
    ({}, 587, "starttls", "relay.lan:587 (STARTTLS, no login)"),
    ({"SMTP_SECURITY": "ssl"}, 465, "ssl", "relay.lan:465 (SSL, no login)"),
    ({"SMTP_SECURITY": "none"}, 25, "none", "relay.lan:25 (not encrypted, no login)"),
    ({"SMTP_SECURITY": "None", "SMTP_PORT": "2525"}, 2525, "none",
     "relay.lan:2525 (not encrypted, no login)"),
    ({"SMTP_PORT": "25"}, 25, "starttls", "relay.lan:25 (STARTTLS, no login)"),
])
def test_a_server_without_a_login(env, port, security, label):
    server = mail_server({**RELAY, **env}, "me@example.com")
    assert (server.port, server.security, server.label) == (port, security, label)
    assert (server.user, server.password) == ("", "")


@pytest.mark.parametrize("env, message", [
    # A forgotten password is still missing, not a server without a login
    ({"SMTP_HOST": "h"}, "without SMTP_PASSWORD"),
    ({"SMTP_HOST": "h", "SMTP_LOGIN": ""}, "without SMTP_PASSWORD"),
    ({**RELAY, "SMTP_LOGIN": "no"}, "SMTP_LOGIN must be 'none' or not set, not 'no'"),
    ({**RELAY, "SMTP_USER": "me"}, "but SMTP_USER is set"),
    ({**RELAY, "SMTP_PASSWORD": "pw", "SMTP_USER": "me"}, "SMTP_USER and SMTP_PASSWORD are set"),
    ({**RELAY, "SMTP_PASSWORD_FILE": "/run/pw"}, "but SMTP_PASSWORD_FILE is set"),
    ({"SMTP_LOGIN": "none", "GMAIL_PASSWORD": "pw"}, "Gmail needs a login"),
    # A password never goes over a connection that is not encrypted
    ({"SMTP_HOST": "h", "SMTP_PASSWORD": "pw", "SMTP_SECURITY": "none"},
     "without SMTP_LOGIN=none"),
])
def test_settings_that_clash_are_named(env, message):
    server, problem = find_mail_server(env, "me@example.com")
    assert server is None and message in problem


# --- sending, to a real server on this machine --------------------------------------


class _Relay(socketserver.StreamRequestHandler):
    """An SMTP server without STARTTLS or AUTH, as a plain relay is."""

    def handle(self):
        said = self.server.said
        self.wfile.write(b"220 relay\r\n")
        while line := self.rfile.readline():
            command = line.decode().strip()
            said.append(command)
            verb = command[:4].upper()
            if verb == "DATA":
                self.wfile.write(b"354 go on\r\n")
                while (text := self.rfile.readline()) not in (b".\r\n", b""):
                    self.server.message.append(text.decode().rstrip())
                self.wfile.write(b"250 taken\r\n")
            elif verb == "RCPT" and self.server.refuses:
                self.wfile.write(b"554 relay access denied for secret-host\r\n")
            elif verb == "QUIT":
                self.wfile.write(b"221 bye\r\n")
                return
            else:
                self.wfile.write(b"250 ok\r\n")


@pytest.fixture
def relay():
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Relay) as server:
        server.said, server.message, server.refuses = [], [], False
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        yield server
        server.shutdown()
        thread.join()


@pytest.fixture
def relay_app(app, relay):
    """The web app, set to send through the relay."""
    app.config.update(SMTP_HOST="127.0.0.1", SMTP_PORT=str(relay.server_address[1]),
                      SMTP_LOGIN="none", SMTP_SECURITY="none", GMAIL_PASSWORD="")
    app.config["CONFIG_PATH"].write_text(yaml.dump({
        "email_sender": "me@example.com", "email_report": "you@example.com", "tasks": []}))
    return app


def _verbs(relay) -> list[str]:
    return [line.split()[0].upper() for line in relay.said]


def test_a_message_is_sent_without_logging_in(relay):
    MailServer("127.0.0.1", relay.server_address[1], "none", "", "").send(
        "me@x.org", ["a@x.org", "b@x.org"], "Subject: Report\r\n\r\nAll is well")
    assert _verbs(relay) == ["EHLO", "MAIL", "RCPT", "RCPT", "DATA", "QUIT"]
    assert "All is well" in relay.message


def test_a_server_without_starttls_is_refused_unless_that_is_set(relay):
    """Without SMTP_SECURITY=none a relay without encryption gets no mail."""
    server = mail_server({"SMTP_HOST": "127.0.0.1", "SMTP_LOGIN": "none",
                          "SMTP_PORT": str(relay.server_address[1])}, "me@x.org")
    with pytest.raises(Exception, match="STARTTLS"):
        server.send("me@x.org", ["a@x.org"], "message")
    assert "MAIL" not in _verbs(relay)


def test_the_test_email_goes_through_it(relay_app, client, relay):
    answer = client.post("/connections/email", json={"recipient": "you@example.com"}).get_json()
    assert answer["success"]
    assert [s["label"] for s in answer["steps"]] == [
        f"Connect to 127.0.0.1:{relay.server_address[1]} (not encrypted, no login)",
        "Send test email to you@example.com"]
    assert "AUTH" not in _verbs(relay)


def test_a_refused_test_email_says_a_login_may_be_needed(relay_app, client, relay):
    relay.refuses = True
    answer = client.post("/connections/email", json={"recipient": "you@example.com"})
    assert not answer.get_json()["success"]
    assert "may need a login" in answer.get_json()["steps"][-1]["detail"]
    assert "secret-host" not in answer.get_data(as_text=True)


def test_the_general_page_says_it_is_used_without_a_login(relay_app, client, monkeypatch):
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    assert "(not encrypted, no login)" in client.get("/general/").get_data(as_text=True)


def test_run_now_checks_the_connection_only(relay_app, relay):
    assert _check_mail(relay_app) is None
    assert set(_verbs(relay)) <= {"EHLO", "QUIT"}
