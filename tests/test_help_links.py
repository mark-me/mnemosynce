"""Help links from the web UI to the documentation.

Every page and section a template links to must exist in docs-site/docs, so
a renamed page or heading fails here instead of leaving a dead link.
"""

import re
import unicodedata
from pathlib import Path

import pytest

from web.docs import docs_url

_ROOT = Path(__file__).resolve().parent.parent
_TEMPLATES = _ROOT / "src" / "web" / "templates" / "web"
_DOCS = _ROOT / "docs-site" / "docs"

# help_link("page", "anchor"...), and the page's help_page / help_anchor
_LINK_RE = re.compile(r'help_link\(\s*"([^"]+)"\s*,\s*(?:"([^"]*)"|None)')
_PAGE_RE = re.compile(r'{%\s*set help_page = "([^"]+)"\s*%}')
_ANCHOR_RE = re.compile(r'{%\s*set help_anchor = "([^"]+)"\s*%}')


def _slug(heading: str) -> str:
    """The id the documentation site gives a heading (Python-Markdown's slugify)."""
    text = unicodedata.normalize("NFKD", heading).encode("ascii", "ignore").decode()
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "-", text)


def _anchors(page: str) -> set[str]:
    text = (_DOCS / f"{page}.md").read_text(encoding="utf-8")
    return {_slug(m.group(1)) for m in re.finditer(r"^#{1,6}\s+(.+?)\s*$", text, re.M)}


def _template_links() -> list[tuple[str, str, str | None]]:
    links = []
    for path in sorted(_TEMPLATES.glob("*.html")):
        text = path.read_text(encoding="utf-8")
        links += [(path.name, page, anchor or None) for page, anchor in _LINK_RE.findall(text)]
        if page := _PAGE_RE.search(text):
            anchor = _ANCHOR_RE.search(text)
            links.append((path.name, page.group(1), anchor.group(1) if anchor else None))
    return links


def test_templates_have_help_links():
    names = {name for name, _, _ in _template_links()}
    for page in ("dashboard.html", "schedule.html", "ssh_keys.html", "connections.html",
                 "config_editor.html", "wizard_config.html", "wizard_schedule.html"):
        assert page in names


@pytest.mark.parametrize("template, page, anchor", _template_links())
def test_help_link_points_to_an_existing_section(template, page, anchor):
    assert (_DOCS / f"{page}.md").is_file(), f"{template}: no docs page {page}"
    if anchor:
        assert anchor in _anchors(page), f"{template}: no section #{anchor} on {page}"


def test_slug_matches_the_site():
    assert _slug("Step 1 — Configuration") == "step-1-configuration"
    assert _slug("Source keys — managed in the web UI") == "source-keys-managed-in-the-web-ui"


@pytest.mark.parametrize("page, anchor, url", [
    ("user/scheduling", None, "https://docs.example/mnemosynce/user/scheduling/"),
    ("user/scheduling", "cron-expression-reference",
     "https://docs.example/mnemosynce/user/scheduling/#cron-expression-reference"),
    ("user/index", None, "https://docs.example/mnemosynce/user/"),
    ("index", None, "https://docs.example/mnemosynce/"),
])
def test_docs_url(app, page, anchor, url):
    app.config["DOCS_URL"] = "https://docs.example/mnemosynce"
    with app.app_context():
        assert docs_url(page, anchor) == url


@pytest.mark.parametrize("path, href", [
    ("/dashboard/", "user/monitoring/#dashboard"),
    ("/schedule/", "user/scheduling/"),
    ("/connections/", "user/setup-wizard/#step-3-connections"),
])
def test_navbar_help_opens_the_page_section(app, client, path, href):
    html = client.get(path).get_data(as_text=True)
    navbar = html[html.index('title="Documentation about this page"') - 300:]
    assert f'href="https://mark-me.github.io/mnemosynce/{href}"' in navbar
    # The title's link goes to the same section
    assert html.count(f'href="https://mark-me.github.io/mnemosynce/{href}"') >= 2
