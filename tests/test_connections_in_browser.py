"""The SSH actions of the Machines page (#354) and the setup wizard, in a browser
(#284): that each button does its action, on the machine and on the page, and what the page says
when it is refused. And the tests of the email and the notifications on the General page (#353).

``test_connections.py`` has what the actions do. These run with the accessibility tests, which
have Chromium, and are skipped or fail without it as they do.
"""

import shutil

import pytest

from tests.other_machine import PASSWORD
from tests.test_first_setup import LOGIN, chromium, new_server  # noqa: F401 (fixtures)

pytestmark = [
    pytest.mark.accessibility,
    pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="needs ssh-keygen"),
]


@pytest.fixture
def page(new_server, chromium, pc):  # noqa: F811
    """A browser that is logged in, with the store and a source on the machine ``pc``, which
    lets nobody in without a password yet. An error in a script fails the test."""
    base, data = new_server
    (data / "backup_config.yml").write_text(
        "email_sender: a@example.com\nemail_report: b@example.com\n"
        f"dir_backup_local: {data}/local\n"
        f"dir_backup_remote: me@pc:{pc.home}/store\n"
        f"tasks:\n  - name: photos\n    dir_source: me@pc:{pc.home}/photos\n")
    pc.set(any_key=False)
    page = chromium.new_context(base_url=base, locale="en-GB").new_page()
    page.set_default_timeout(15_000)
    problems = []
    page.on("pageerror", lambda exc: problems.append(str(exc)))
    page.on("dialog", lambda dialog: (problems.append(dialog.message), dialog.accept()))
    page.goto("/login")
    page.fill("input[name=username]", LOGIN[0])
    page.fill("input[name=password]", LOGIN[1])
    page.click("main button[type=submit]")
    page.wait_for_url(lambda url: "/login" not in url)
    yield page
    assert problems == []


@pytest.fixture
def finished(monkeypatch):
    """The setup is finished: the ordinary pages open."""
    monkeypatch.setattr("web.setup_guard.is_setup_complete", lambda *args, **kwargs: True)


CARD = "#machine-pc"


def _shown(page, where=f"{CARD} > summary") -> list[str]:
    return [b.inner_text() for b in page.query_selector_all(f"{where} .badge") if b.is_visible()]


def _made_ready(page, pc, new_server, address) -> None:  # noqa: F811
    """Make the machine of the store ready with its card, which the page and the wizard share."""
    page.goto(address)
    assert _shown(page) == ["No key", "Host key not trusted", "Not tested"]
    page.click(f"{CARD} [data-action=test]")
    page.wait_for_selector(f"{CARD} [data-login] .badge:text('Failed')")
    assert "SSH login as me@pc" in page.inner_text(f"{CARD} [data-steps]")

    page.click(f"{CARD} button:has-text('Make a key for it')")
    page.wait_for_selector(f"{CARD}[open] [data-action=install]")     # it is open again
    assert _shown(page) == ["Host key not trusted", "Not tested"]
    pc.set(key=next((new_server[1] / "ssh").glob("*.pub")).read_text().strip())

    def install(password, says):
        page.fill(f"{CARD} [data-password]", password)
        page.click(f"{CARD} [data-action=install]")
        page.wait_for_selector(f"{CARD} [data-steps]:has-text(\"{says}\")")
        assert page.input_value(f"{CARD} [data-password]") == ""

    install("", "Enter the password of that machine")
    install(PASSWORD, "not yet trusted")
    assert not pc.calls("sshpass")
    page.click(f"{CARD} [data-action=trust]")
    page.wait_for_selector(f"{CARD} [data-trust-steps]:has-text('is trusted from now on')")
    assert _shown(page) == ["Not tested"]
    install("wrong", "Permission denied")
    install(PASSWORD, "Public key added to me@pc")

    page.click(f"{CARD} [data-action=test]")
    page.click(f"{CARD} .js-create-dir")
    page.wait_for_selector(f"{CARD} [data-login] .badge:text('Tested')")     # it tests again
    assert (pc.home / "store").is_dir()
    assert _shown(page) == ["Ready"]


def test_a_machine_is_made_ready_from_its_card(page, pc, new_server, finished):  # noqa: F811
    _made_ready(page, pc, new_server, "/machines/")
    page.goto("/machines/")
    assert not page.is_visible(f"{CARD} [data-action=test]")      # one line now
    page.click(f"{CARD} > summary")
    pc.set(on=False)
    page.click(f"{CARD} [data-action=test]")
    page.wait_for_selector(f"{CARD} [data-steps]:has-text('No answer to ping')")
    assert _shown(page) == ["Ready"]      # as the dashboard has it


def test_another_machine(page, pc, new_server, finished):  # noqa: F811
    page.goto("/machines/")

    def act(button, says, **fields):
        for name, value in fields.items():
            page.fill(f"#ssh-{name}", value)
        page.click(button)
        page.wait_for_selector(f"#ssh-steps:has-text('{says}')")
        return page.text_content("#ssh-steps")

    act("#ssh-btn", "is not a user name", user="-you", host="pc")
    assert "Failed:" in act("#ssh-btn", "SSH login as you@pc", user="you")
    pc.set(any_key=True)
    pc.home.joinpath("store").mkdir()
    assert "Failed:" not in act("#ssh-btn", "exists", user="me", path=str(pc.home / "store"))
    act("#trust-btn", "is not the name or address", host="me@nas")
    act("#trust-btn", "is trusted from now on", host="nas")
    act("#trust-btn", "is trusted already")
    pc.set(on=False)
    act("#trust-btn", "No host key found", host="attic")

    # A key gives it a card, where the user is still to fill in
    pc.set(on=True, any_key=False)
    page.click("form:has(#ssh-host) button[type=submit]")
    page.wait_for_selector("#machine-attic[open]")
    assert "Not in the configuration" in page.inner_text("#machine-attic > summary")
    page.click("#machine-attic [data-action=test]")
    page.wait_for_selector("#machine-attic [data-steps]:has-text('User and Host are required')")
    pc.set(any_key=True)
    page.fill("#machine-attic [data-field=user]", "me")
    page.click("#machine-attic [data-action=test]")
    page.wait_for_selector("#machine-attic [data-steps]:has-text('SSH login as me@attic')")


def test_the_setup_wizard(page, pc, new_server):  # noqa: F811
    page.goto("/setup/machines")
    assert page.inner_text("#next-btn").strip() == "Skip for now"
    _made_ready(page, pc, new_server, "/setup/machines")
    page.wait_for_selector("#all-ready:visible")
    assert page.inner_text("#next-btn").strip() == "Next"
    assert "btn-primary" in page.get_attribute("#next-btn", "class")
    assert page.url.split("#")[0].endswith("/setup/machines")

    # The email has no part in that: it says for itself how it went
    page.route("**/connections/email", lambda route: route.fulfill(json={
        "success": False, "steps": [{"label": "Send", "ok": False, "detail": "refused"}]}))
    page.click("#email-btn")
    page.wait_for_selector("#badge-email:has-text('Failed')")
    assert "refused" in page.inner_text("#email-steps")
    page.click("#next-btn")
    page.wait_for_url("**/setup/schedule")


def test_the_general_page_tests_the_email_and_the_notifications(page, finished, monkeypatch):
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    asked = []

    def answer(route):
        asked.append((route.request.url.rsplit("/", 1)[1], route.request.post_data_json))
        route.fulfill(json={"success": False, "steps": [
            {"label": "Connect", "ok": True}, {"label": "Send", "ok": False, "detail": "refused"}]})

    page.route("**/connections/email", answer)
    page.route("**/connections/notification", answer)
    page.goto("/general/")
    assert page.is_disabled("#notify-btn")      # none are set in this server
    page.fill("#email-recipient", "you@example.com")
    page.click("#email-btn")
    page.wait_for_selector("#email-steps :text('refused')")
    assert "Run test" in page.inner_text("#email-btn") and page.is_enabled("#email-btn")
    page.eval_on_selector("#notify-btn", "button => button.disabled = false")
    page.click("#notify-btn")
    page.wait_for_selector("#notify-steps :text('refused')")
    assert asked == [("email", {"recipient": "you@example.com"}), ("notification", {})]
    # The tests are no part of the form, and the page did not leave
    assert page.url.endswith("/general/")
