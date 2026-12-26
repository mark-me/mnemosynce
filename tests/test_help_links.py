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
_LINK_RE = re.compile(
    # help_link(page, anchor, …), and field_hint(id, text, page, anchor, …) by its last three
    r'(?:help_link\(\s*|field_hint\((?:(?!\)\s*}}).)*?,\s*)"(user/[^"]+)"\s*,\s*(?:"([^"]*)"|None)',
    re.S)
_PAGE_RE = re.compile(r'{%\s*set help_page = "([^"]+)"\s*%}')
_ANCHOR_RE = re.compile(r'{%\s*set help_anchor = "([^"]+)"\s*%}')


def _slug(heading: str) -> str:
    """The id the documentation site gives a heading (Python-Markdown's slugify).
    An icon in it, such as ``:lucide-tag:``, is no part of the id."""
    heading = re.sub(r":[a-z]+(?:-[a-z0-9]+)+:", "", heading)
    text = unicodedata.normalize("NFKD", heading).encode("ascii", "ignore").decode()
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "-", text)


def _anchors(page: str) -> set[str]:
    """The ids of the headings on a docs page. Lines in fenced code blocks,
    such as shell comments, are not headings and get no id."""
    anchors = set()
    fence = None
    for line in (_DOCS / f"{page}.md").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"^\s*(`{3,}|~{3,})", line):
            if fence is None:
                fence = m.group(1)
            elif m.group(1).startswith(fence):
                fence = None
            continue
        if fence is None and (m := re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)):
            own = re.search(r"\{\s*#([\w-]+)\s*\}$", m.group(1))  # an id given by hand
            anchors.add(own.group(1) if own else _slug(m.group(1)))
    return anchors


def _template_links() -> list[tuple[str, str, str | None]]:
    links = []
    for path in sorted(_TEMPLATES.glob("*.html")):
        text = path.read_text(encoding="utf-8")
        links += [(path.name, page, anchor or None) for page, anchor in _LINK_RE.findall(text)]
        if page := _PAGE_RE.search(text):
            anchor = _ANCHOR_RE.search(text)
            links.append((path.name, page.group(1), anchor.group(1) if anchor else None))
    return links


# Pages without a title to put help next to; the navbar's Help still works
_NO_TITLE_HELP = {"login.html", "wizard_base.html", "csrf_error.html"}


def _pages() -> list[str]:
    """The templates that are a page: those that extend a layout."""
    return sorted(
        path.name for path in _TEMPLATES.glob("*.html")
        if path.read_text(encoding="utf-8").lstrip().startswith("{% extends")
        and path.name not in _NO_TITLE_HELP
    )


def test_every_page_is_found():
    assert {"index.html", "dashboard.html", "history.html", "progress.html",
            "wizard_ssh_keys.html", "wizard_connections.html"} <= set(_pages())


@pytest.mark.parametrize("template", _pages())
def test_page_names_its_docs_and_links_them_at_its_title(template):
    text = (_TEMPLATES / template).read_text(encoding="utf-8")
    assert _PAGE_RE.search(text), f"{template} sets no help_page"
    assert "help.page_help(help_page" in text, f"{template} has no help next to its title"


def test_code_comments_are_not_sections(tmp_path, monkeypatch):
    (tmp_path / "page.md").write_text(
        "# Title\n\n```bash\n# not a heading\n```\n\n## Real section\n", encoding="utf-8"
    )
    monkeypatch.setattr(f"{__name__}._DOCS", tmp_path)
    assert _anchors("page") == {"title", "real-section"}


@pytest.mark.parametrize("template, page, anchor", _template_links())
def test_help_link_points_to_an_existing_section(template, page, anchor):
    assert (_DOCS / f"{page}.md").is_file(), f"{template}: no docs page {page}"
    if anchor:
        assert anchor in _anchors(page), f"{template}: no section #{anchor} on {page}"


def test_slug_matches_the_site():
    assert _slug("Step 2 — Tasks") == "step-2-tasks"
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
    ("/connections/", "user/setup-wizard/#step-4-connections"),
])
def test_navbar_help_opens_the_page_section(app, client, path, href):
    html = client.get(path).get_data(as_text=True)
    navbar = html[html.index('title="Documentation about this page"') - 300:]
    assert f'href="https://mark-me.github.io/mnemosynce/{href}"' in navbar
    # The title's link goes to the same section
    assert html.count(f'href="https://mark-me.github.io/mnemosynce/{href}"') >= 2
