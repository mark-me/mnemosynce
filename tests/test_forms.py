"""Every button submits the form it seems to: a form inside another form does not exist for a
browser, which leaves the inner one out, so its button submits the outer one."""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from web.scheduler import load_schedule, save_schedule

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "web" / "templates"


class Forms(HTMLParser):
    """The forms of a page, and the form each button submits, as a browser sees them."""

    def __init__(self, html: str):
        super().__init__()
        self.open = None        # the form we are in
        self.nested = []        # the line of each form inside another
        self.actions = {}       # id -> action
        self.buttons = {}       # text -> the form's action, or the id it names
        self._button = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            if self.open is not None:
                self.nested.append(self.getpos()[0])
                return
            self.open = attrs.get("action", "")
            self.actions[attrs.get("id")] = self.open
        elif tag == "button":
            self._button = attrs.get("form"), self.open

    def handle_endtag(self, tag):
        if tag == "form":
            self.open = None
        elif tag == "button":
            self._button = None

    def handle_data(self, data):
        if self._button and data.strip():
            self.buttons[data.strip()] = self._button

    def submits(self, text: str) -> str:
        """The address the button *text* posts to."""
        named, around = self.buttons[text]
        return self.actions[named] if named else around


def _source(name: str) -> str:
    """A template with what it includes in its place, and without Jinja's own tags."""
    html = (TEMPLATES / name).read_text(encoding="utf-8")
    html = re.sub(r"{%-?\s*include\s+[\"']([^\"']+)[\"'].*?%}", lambda m: _source(m[1]), html)
    return re.sub(r"{#.*?#}|{%.*?%}|{{.*?}}", "", html, flags=re.S)


@pytest.mark.parametrize(
    "name", sorted(str(p.relative_to(TEMPLATES)) for p in TEMPLATES.rglob("*.html")))
def test_no_form_inside_a_form(name):
    assert Forms(_source(name)).nested == []


def test_a_form_inside_a_form_is_found():
    page = Forms('<form action="/save"><form action="/remove">'
                 '<button>Remove</button></form></form>')
    assert page.nested == [1]
    assert page.submits("Remove") == "/save"


def test_revert_discards_the_edits(app, client):
    config = Path(app.config["CONFIG_PATH"])
    saved = config.read_text(encoding="utf-8")
    # The page with an edit that Save refused, which is still in the editor
    page = client.post("/config/", data={"raw_yaml": "tasks: [edited]\n"}).get_data(as_text=True)
    assert "[edited]" in page

    forms = Forms(page)
    assert forms.submits("Save") == "/config/"
    assert forms.submits("Discard changes") == "/config/reset"
    page = client.post("/config/reset", follow_redirects=True).get_data(as_text=True)
    assert "Your changes are discarded" in page and "[edited]" not in page
    assert config.read_text(encoding="utf-8") == saved


def test_remove_in_the_wizard_removes_the_schedule(app, client):
    save_schedule(app, {"cron": "0 2 * * *", "enabled": True})
    forms = Forms(client.get("/setup/schedule").get_data(as_text=True))
    assert forms.submits("Save schedule").startswith("/schedule/save")

    response = client.post(forms.submits("Remove"))
    assert response.location.endswith("/setup/schedule")
    assert not load_schedule(app)
    assert "Remove" not in Forms(client.get("/setup/schedule").get_data(as_text=True)).buttons
