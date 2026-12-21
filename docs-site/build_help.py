"""Build the user guide alone, as the help the web app serves under /help/.

The image carries this build, so the help always describes the version that
runs (see docs/project/features/help-in-the-app.md). It is the site of
zensical.toml with only the user guide: its pages, the images they show, and
its part of the navigation, without tabs and without the fonts the site loads
from Google, as
the web app loads nothing from outside: the build fails when a page would.

    uv run --extra docs python build_help.py [--strict] [<site_dir>]

The site goes to <site_dir>, ../help by default, where the web app looks for it
(HELP_DIR). Run from this folder.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE / "docs"
# What the help holds: the user guide's pages and the images they show
PARTS = ("user", "images")
GUIDE = "User guide"


def help_config(config: dict, docs_dir: Path, site_dir: Path) -> dict:
    """The site's configuration (zensical.toml as read), for the help: the
    user guide's navigation, the given folders, and no fonts from outside.

    Without tabs: the site's tabs are its guides, and the help holds one, so
    the tabs would be the user guide's groups, each showing only its own
    pages in the sidebar. Without them the sidebar has the groups that fold,
    as on the site."""
    project = dict(config["project"])
    guide = next(item[GUIDE] for item in project["nav"] if GUIDE in item)
    project["nav"] = guide
    project["docs_dir"] = docs_dir.name
    project["site_dir"] = site_dir.name
    project["site_description"] = "The Mnemosynce user guide"
    project.pop("site_url", None)
    theme = dict(project.get("theme", {}))
    theme["font"] = False
    theme["features"] = [f for f in theme.get("features", [])
                         if not f.startswith("navigation.tabs")]
    project["theme"] = theme
    return {**config, "project": project}


def to_toml(config: dict) -> str:
    """*config* as TOML: a table per top-level key, everything in it inline.
    JSON's strings, numbers and booleans are TOML's too."""
    def value(v) -> str:
        if isinstance(v, dict):
            return "{ " + ", ".join(f"{json.dumps(k)} = {value(x)}" for k, x in v.items()) + " }"
        if isinstance(v, list):
            return "[" + ", ".join(value(x) for x in v) + "]"
        return json.dumps(v)

    lines = []
    for table, items in config.items():
        lines.append(f"[{table}]")
        lines += [f"{json.dumps(k)} = {value(v)}" for k, v in items.items()]
    return "\n".join(lines) + "\n"


# What makes a page load something from outside: a script or stylesheet from
# another site, a font from Google, or a diagram, for which the theme fetches
# mermaid from unpkg
_OUTSIDE = re.compile(
    r'<(?:script|link)[^>]+(?:src|href)="(?:https?:)?//[^"]+"|fonts\.googleapis|class="mermaid"'
)


def outside_resources(site_dir: Path) -> list[str]:
    """The pages of the built help that would load something from outside,
    each with what: ``user/x/index.html: class="mermaid"``."""
    found = []
    for page in sorted(site_dir.rglob("*.html")):
        for match in sorted(set(_OUTSIDE.findall(page.read_text(encoding="utf-8")))):
            found.append(f"{page.relative_to(site_dir)}: {match}")
    return found


def build(site_dir: Path, strict: bool = False) -> None:
    """Build the help into *site_dir*, from a copy of the user guide's pages."""
    config = tomllib.loads((HERE / "zensical.toml").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        docs_dir = Path(tmp) / "docs"
        for part in PARTS:
            shutil.copytree(DOCS / part, docs_dir / part)
        # Zensical builds only into a folder within its project: here, then moved
        built = Path(tmp) / "site"
        config_file = Path(tmp) / "zensical.toml"
        config_file.write_text(to_toml(help_config(config, docs_dir, built)), encoding="utf-8")
        cmd = [sys.executable, "-m", "zensical", "build", "--clean", "-f", str(config_file)]
        subprocess.run(cmd + (["--strict"] if strict else []), check=True, cwd=tmp)
        if found := outside_resources(built):
            raise SystemExit("The help would load from outside the web app:\n" + "\n".join(found))
        shutil.rmtree(site_dir, ignore_errors=True)
        shutil.copytree(built, site_dir)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--strict"]
    build(Path(args[0]) if args else HERE.parent / "help", strict="--strict" in sys.argv)
