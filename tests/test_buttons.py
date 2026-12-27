"""What the colour of a button means (#280): one filled button per page, red for what removes
or replaces, yellow for going on after a warning, and grey for the rest. The last part looks
at each page in a browser, and runs with the accessibility tests.
"""

import re

import pytest

from tests.test_accessibility import (  # noqa: F401 (fixtures)
    PAGES,
    REPO,
    _open,
    chromium,
    demo,
    page,
)

WEB = REPO / "src" / "web"
SOURCES = [*(WEB / "templates" / "web").glob("*.html"), *(WEB / "static" / "js").glob("*.js")]

# The filled button of each page, or none. A new page goes in here too.
FILLED = {
    "home": None, "dashboard": None, "history-of-a-task": "Run now", "space": None,
    "space-remote": None, "space-large": None,
    "store-refused": "Use the local store as it is",
    "source-empty": "Back up photos without files",
    "activity": "Run now", "activity-idle": "Run now",
    "snapshot-tasks": None, "snapshots": "Find", "found": "Find", "browse": None,
    "snapshots-remote": None, "browse-remote": None, "restore-remote": "Restore",
    "changes": "Compare", "restore": "Restore", "check": None,
    "trial": None, "trial-failed": None,
    "pin": "Pin the snapshot", "pinned": "Save the note",
    "editor": "Save", "config-history": None, "config-version": "Put this version back",
    "general": "Save", "tasks": "Add a task", "tasks-found": "Add a task",
    "task-new": "Save", "task-form": "Save",
    "task-found": "Save",
    "task-delete": "Delete the task", "schedule": "Save",
    "machines": None, "transfer": None, "copy-choose": None, "copy-none": None,
    "import": "Import",
    "wizard-stores": "Save and go on", "wizard-task": "Save task", "wizard-tasks": "Next",
    "wizard-task-new": "Save task", "wizard-task-edit": "Save task",
    "wizard-config": "Save configuration", "wizard-machines": None, "wizard-found": "Next",
    "wizard-schedule": "Save schedule", "login": "Log in",
}
RED = {"task-delete", "import"}
YELLOW = {"store-refused", "source-empty"}


def _uses(colour: str) -> set[str]:
    return {path.name for path in SOURCES
            if re.search(rf"\bbtn-{colour}\b", path.read_text(encoding="utf-8"))}


def test_the_other_colours_are_not_used():
    # copy_key.js shows on the button itself, for a moment, that it copied
    assert _uses("success") == {"copy_key.js"}
    for colour in ("info", "secondary", "light", "dark", "outline-primary", "outline-success",
                   "outline-warning", "outline-info"):
        assert _uses(colour) == set(), colour


def test_yellow_and_red_are_only_for_a_warning_and_for_what_removes():
    assert _uses("warning") == {"_confirm_save.html", "dashboard.html"}
    assert _uses("danger") == {"task_delete.html", "transfer_review.html"}


def test_every_page_says_which_button_is_filled():
    assert FILLED.keys() == PAGES.keys()


def test_the_filled_button_of_the_login_page(client):
    html = client.get("/login").get_data(as_text=True)
    (button,) = re.findall(r'<button[^>]*btn-primary.*?</button>', html, re.S)
    assert FILLED["login"] in button


# --- in a browser -------------------------------------------------------------------

SHOWN = """() => [...document.querySelectorAll('.btn')]
  .filter(b => b.checkVisibility() && /\\bbtn-(primary|danger|warning)\\b/.test(b.className))
  .map(b => [b.className.match(/\\bbtn-(primary|danger|warning)\\b/)[1],
             b.textContent.trim().replace(/\\s+/g, ' '), !!b.closest('.alert')])"""


@pytest.mark.accessibility
def test_the_filled_button_of_each_page(page, demo):  # noqa: F811
    wrong = []
    for name, text in FILLED.items():
        if name == "login":
            continue
        _open(page, demo, name)
        colour = "danger" if name in RED else "warning" if name in YELLOW else "primary"
        want = [[colour, text, name in YELLOW]] if text else []
        if (found := page.evaluate(SHOWN)) != want:
            wrong.append(f"{name}: {found}")
    demo.state("")
    assert wrong == []


@pytest.mark.accessibility
def test_the_wizards_editor_goes_on_once_all_is_saved(page, demo):  # noqa: F811
    demo.state("wizard-tasks")
    try:
        page.goto(demo.base + "/setup/config")
        assert [b[1] for b in page.evaluate(SHOWN)] == ["Next"]
        page.evaluate("() => document.querySelector('.CodeMirror').CodeMirror"
                      ".replaceRange('# a note\\n', {line: 0, ch: 0})")
        assert [b[1] for b in page.evaluate(SHOWN)] == ["Save configuration"]
        page.evaluate("() => document.querySelector('.CodeMirror').CodeMirror.undo()")
        assert [b[1] for b in page.evaluate(SHOWN)] == ["Next"]
    finally:
        demo.state("")
