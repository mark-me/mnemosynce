"""The documentation's own checks, as the playbook asks: the navigation, the pictures, the
environment variables, the data model, and the version at the foot of the help."""

import hashlib
import importlib.util
import re
import tomllib
from pathlib import Path

from backup_server.database import LogDB

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "docs-site"
DOCS = SITE / "docs"

_spec = importlib.util.spec_from_file_location("build_help_for_docs", SITE / "build_help.py")
build_help = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_help)


def _nav_pages(nav) -> list[str]:
    """Every page the navigation of zensical.toml names, groups unfolded."""
    if isinstance(nav, str):
        return [nav]
    if isinstance(nav, list):
        return [page for item in nav for page in _nav_pages(item)]
    return [page for item in nav.values() for page in _nav_pages(item)]


def test_the_navigation_names_every_page_and_only_pages_that_exist():
    config = tomllib.loads((SITE / "zensical.toml").read_text(encoding="utf-8"))["project"]
    named = _nav_pages(config["nav"])
    missing = [page for page in named if not (DOCS / page).is_file()]
    assert not missing, f"named in the navigation, but not there: {missing}"
    pages = {str(page.relative_to(DOCS)) for page in DOCS.rglob("*.md")}
    unnamed = sorted(pages - set(named))
    assert not unnamed, f"pages the navigation does not name: {unnamed}"


def test_a_changed_stylesheet_or_script_has_a_new_address():
    """GitHub Pages lets a browser keep a file for ten minutes: without a new address, a new page
    shows with the old stylesheet."""
    config = tomllib.loads((SITE / "zensical.toml").read_text(encoding="utf-8"))["project"]
    named = config["extra_css"] + config["extra_javascript"]
    files = [address.partition("?")[0] for address in named]
    assert named == [f"{file}?v={hashlib.sha256((DOCS / file).read_bytes()).hexdigest()[:8]}"
                     for file in files], "write these addresses in docs-site/zensical.toml"


def test_every_picture_a_page_shows_is_there():
    missing = []
    for page in DOCS.rglob("*.md"):
        # Examples in code blocks and code spans are not pictures.
        text = re.sub(r"```.*?```|`[^`\n]*`", "", page.read_text(encoding="utf-8"), flags=re.S)
        targets = re.findall(r"!\[[^\]]*\]\(([^)\s]+)", text)
        targets += re.findall(r'<img[^>]+src="([^"]+)"', text)
        for target in targets:
            if target.startswith(("http://", "https://")):
                continue
            if not (page.parent / target.split("#")[0]).resolve().is_file():
                missing.append(f"{page.relative_to(DOCS)}: {target}")
    assert not missing, missing


# Read by the code but set by the image or by Flask, not by whoever runs Mnemosynce.
_NOT_A_SETTING = {"APP_VERSION", "HELP_DIR", "WERKZEUG_RUN_MAIN"}


def test_every_environment_variable_the_app_reads_is_described():
    read = set()
    for source in (ROOT / "src").rglob("*.py"):
        code = source.read_text(encoding="utf-8")
        read |= set(re.findall(r"""environ(?:\.get)?[(\[]\s*["']([A-Z][A-Z0-9_]+)["']""", code))
        read |= set(re.findall(r"""getenv\(\s*["']([A-Z][A-Z0-9_]+)["']""", code))
    guide = "\n".join(page.read_text(encoding="utf-8") for page in (DOCS / "user").rglob("*.md"))
    undescribed = sorted(name for name in read - _NOT_A_SETTING if f"`{name}`" not in guide)
    assert read, "no environment variables found: the pattern no longer matches the code"
    assert not undescribed, f"read by the app, but not in the user guide: {undescribed}"


def _first_column(section: str) -> set[str]:
    """The names in backticks that open the rows of the tables in *section*."""
    return set(re.findall(r"^\| `(\w+)` \|", section, re.MULTILINE))


def test_the_data_model_names_every_table_and_only_tables_that_exist(db: LogDB):
    tables = {name for (name,) in db.db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
    columns = {row[1] for row in db.db.execute("PRAGMA table_info(task_run)")}
    page = (DOCS / "developer" / "data-model.md").read_text(encoding="utf-8")
    diagram = page.split("```mermaid", 1)[1].split("```", 1)[0]
    overview, task_run = page.split("## The tables", 1)[1].split("### `task_run`", 1)
    drawn = set(re.findall(r"^    ([a-z_]+) \{", diagram, re.MULTILINE))
    assert _first_column(overview) == tables, "the table of tables differs from the database"
    assert drawn == tables, "the diagram differs from the database"
    assert _first_column(task_run.split("\n## ", 1)[0]) == columns, "task_run has other columns"


def test_the_help_says_its_version_at_the_foot_of_each_page(tmp_path):
    # The theme puts the copyright line at the foot of each page; the build itself runs in
    # the docs workflow, with Zensical.
    config = tomllib.loads((SITE / "zensical.toml").read_text(encoding="utf-8"))
    version = "1.0.0+test.1"
    help_config = build_help.help_config(config, tmp_path / "docs", tmp_path / "site", version)
    project = help_config["project"]
    assert project["copyright"] == f'{config["project"]["copyright"]} · version {version}'


def test_the_image_builds_its_help_with_its_version():
    dockerfile = (ROOT / "docker" / "Dockerfile").read_text(encoding="utf-8")
    help_stage = dockerfile.split("FROM ")[1]
    assert "ARG APP_VERSION" in help_stage
    assert 'build_help.py --strict --version "${APP_VERSION}"' in help_stage


def test_the_drawing_of_the_readme_is_that_of_the_home_page():
    spec = importlib.util.spec_from_file_location("readme_drawing", SITE / "readme_drawing.py")
    readme_drawing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(readme_drawing)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for picture, svg in readme_drawing.drawings().items():
        assert picture.read_text(encoding="utf-8") == svg, "run docs-site/readme_drawing.py"
        assert "var(" not in svg
        assert picture.relative_to(ROOT).as_posix() in readme


def test_the_home_page_opens_with_the_banner_of_the_readme():
    # The site cannot reach outside its own folder, so it has a copy: a new banner goes to both.
    readme_banner = ROOT / "assets" / "images" / "banner.png"
    assert (DOCS / "images" / "banner.png").read_bytes() == readme_banner.read_bytes()
    page = (DOCS / "index.md").read_text(encoding="utf-8")
    page = re.sub(r"\A---\n.*?\n---\n", "", page, flags=re.S)
    heading, first, *_ = [line for line in page.splitlines() if line.strip()]
    # The heading is hidden, as the picture holds the title; the picture is what follows it at once.
    assert re.fullmatch(r"# Mnemosynce \{ [^}]*\.home-title\b[^}]*\}", heading), heading
    banner = r"!\[[^\]]+\]\(images/banner\.png\)\{ [^}]*\.home-banner\b[^}]*\}"
    assert re.fullmatch(banner, first), first
