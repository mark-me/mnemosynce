"""The SSH actions of the Connections page, the SSH keys page and the setup wizard, in a browser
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


def _reach_the_store(page, pc, data) -> None:
    """Make a key for the store, trust its host key and install the key, in the section that
    the SSH keys page and the wizard both have."""
    box, results = "[data-remote-store]", "#remote-store-key [data-results]"
    page.click("#remote-store-key form button:has-text('Make a key for it')")
    page.wait_for_selector(f"{box} [data-action=install]")
    key = next((data / "ssh").glob("*.pub")).read_text().strip()
    pc.set(key=key)

    def act(action, says):
        page.click(f"{box} [data-action={action}]")
        page.wait_for_selector(f"{results} li:has-text(\"{says}\")")
        return page.inner_text(results)

    assert "Failed" in act("install", "Enter the store's password first")
    page.fill(f"{box} [data-password]", PASSWORD)
    act("install", "not yet trusted")
    assert not pc.calls("sshpass")
    act("trust", "is trusted from now on")
    page.fill(f"{box} [data-password]", "wrong")
    act("install", "Permission denied")
    assert page.input_value(f"{box} [data-password]") == ""
    page.fill(f"{box} [data-password]", PASSWORD)
    act("install", "Public key added to me@pc")
    assert pc.keys.read_text() == key + "\n"
    act("test", "make the folder on that machine first")
    (pc.home / "store").mkdir()
    assert "Failed" not in act("test", "exists")


def test_the_ordinary_pages(page, pc, new_server, finished):  # noqa: F811
    page.goto("/connections/")
    page.click("#target-btn-1")
    page.wait_for_selector("#target-badge-1:has-text('Failed')")

    page.goto("/ssh-keys/")
    _reach_the_store(page, pc, new_server[1])

    page.goto("/connections/")
    assert page.inner_text("#target-badge-1") == "Tested"        # by the test on the other page
    page.click("#target-btn-1")
    page.wait_for_selector("#target-steps-1:has-text('exists')")
    page.click("#target-trust-1")
    page.wait_for_selector("#target-steps-1:has-text('is trusted already')")

    page.fill("#ssh-user", "-you")
    page.fill("#ssh-host", "pc")
    page.click("#ssh-btn")
    page.wait_for_selector("#ssh-steps:has-text('is not a user name')")
    page.fill("#ssh-user", "you")
    page.fill("#ssh-host", "pc")
    page.click("#ssh-btn")
    page.wait_for_selector("#ssh-steps:has-text('SSH login as you@pc')")
    assert "Failed:" in page.text_content("#ssh-steps")
    page.fill("#ssh-user", "me")
    page.fill("#ssh-path", str(pc.home / "store"))
    page.click("#ssh-btn")
    page.wait_for_selector("#ssh-steps:has-text('exists')")
    assert "Failed:" not in page.text_content("#ssh-steps")

    page.fill("#trust-host", "me@nas")
    page.click("#trust-btn")
    page.wait_for_selector("#trust-steps:has-text('is not the name or address')")
    page.fill("#trust-host", "nas")
    page.click("#trust-btn")
    page.wait_for_selector("#trust-steps:has-text('is trusted from now on')")
    pc.set(on=False)
    page.fill("#trust-host", "attic")
    page.click("#trust-btn")
    page.wait_for_selector("#trust-steps:has-text('No host key found')")


def test_the_setup_wizard(page, pc, new_server):  # noqa: F811
    page.goto("/setup/ssh-keys")
    _reach_the_store(page, pc, new_server[1])
    (pc.home / "store").rmdir()
    pc.keys.unlink()

    page.goto("/setup/connections")
    page.click("#ssh-btn-1")
    page.wait_for_selector("#badge-ssh-1:has-text('Failed')")

    page.click("#copy-btn-1")
    page.wait_for_selector("#copy-form-1.show")
    page.fill("#copy-form-1 input[type=password]", "wrong")
    page.click("#copy-submit-1")
    page.wait_for_selector("#ssh-steps-1:has-text('Permission denied')")
    page.fill("#copy-form-1 input[type=password]", PASSWORD)
    page.click("#copy-submit-1")
    page.wait_for_selector("#ssh-steps-1:has-text('Public key added to me@pc')")
    assert pc.keys.exists()

    page.click("#ssh-btn-1")
    page.click("#ssh-steps-1 .js-create-dir")
    page.wait_for_selector("#badge-ssh-1:has-text('Passed')")     # it tests again by itself
    assert (pc.home / "store").is_dir()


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
