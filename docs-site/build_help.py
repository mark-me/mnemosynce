"""Build the user guide alone, as the help the web app serves under /help/.

The image carries this build, so the help always describes the version that
runs (see docs/project/features/help-in-the-app.md). It is the site of
zensical.toml with only the user guide: its pages, the images they show, and
its part of the navigation, without tabs and without the fonts the site loads
from Google, as the web app loads nothing from outside: the build fails when a
page would. Each page follows the web app's light or dark theme (see
follow_the_app()).

    uv run --extra docs python build_help.py [--strict] [--version <version>] [<site_dir>]

The foot of each page says which version of the app the help belongs to: the
copyright line with " · version <version>" after it, dev by default.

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
# What the help holds: the user guide's pages, the images they show, and the
# stylesheet and the script of the screenshots among them
PARTS = ("user", "images", "stylesheets", "javascripts")
GUIDE = "User guide"


def help_config(config: dict, docs_dir: Path, site_dir: Path, version: str = "dev") -> dict:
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
    project["copyright"] = f'{project.get("copyright", "Mnemosynce")} · version {version}'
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


# The theme's first script in each page's head, which defines __md_get and
# __md_set; its palette script, at the start of the body, reads the colours
# stored with them. The web app's script goes in after the first, so it runs
# before the second.
_MD_SCOPE = re.compile(r'<script>__md_scope=new URL\(.*?</script>', re.S)

# The web app keeps its theme in localStorage as bs-theme, light or dark, and
# the help is served from the same origin under /help/. Before the theme reads
# its colours, this stores the palette of the app's theme as the help's own; a
# click on the help's toggle stores the theme back for the app. Without a
# choice in the app or the help, it is the system's: the theme would choose
# that too, but only once its bundle has loaded, after the page showed light.
_FOLLOW_THE_APP = """<script>(function () {
  var palettes = %s;
  try {
    var theme = localStorage.getItem("bs-theme");
    if (!theme && !__md_get("__palette")) {
      theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    var index = palettes.findIndex(function (p) { return p.dark === (theme === "dark"); });
    if (theme && index >= 0) {
      var p = palettes[index];
      __md_set("__palette", {index: index, color: {media: p.media, scheme: p.scheme,
                                                   primary: p.primary, accent: p.accent}});
    }
  } catch (e) {}
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (input.name !== "__palette") return;
    var dark = input.getAttribute("data-md-color-scheme") === "slate";
    try { localStorage.setItem("bs-theme", dark ? "dark" : "light"); } catch (e) {}
  });
})();</script>"""


def _colours(palettes: list[dict]) -> list[dict]:
    """The theme's palettes (zensical.toml) as the script stores them, each
    marked dark or not."""
    return [{"dark": p.get("scheme") == "slate", "media": p.get("media", ""),
             "scheme": p.get("scheme", "default"), "primary": p.get("primary", ""),
             "accent": p.get("accent", "")} for p in palettes]


def follow_the_app(page: str, palettes: list[dict]) -> str:
    """*page* with the script that gives it the web app's light or dark theme.

    Raises:
        ValueError: When the page lacks the theme's script that it goes after,
            so a new version of the theme cannot leave it out unnoticed.
    """
    found = _MD_SCOPE.search(page)
    if not found:
        raise ValueError("the theme's __md_scope script was not found")
    script = _FOLLOW_THE_APP % json.dumps(_colours(palettes))
    return page[:found.end()] + script + page[found.end():]


def build(site_dir: Path, strict: bool = False, version: str = "dev") -> None:
    """Build the help into *site_dir*, from a copy of the user guide's pages."""
    config = tomllib.loads((HERE / "zensical.toml").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        docs_dir = Path(tmp) / "docs"
        for part in PARTS:
            shutil.copytree(DOCS / part, docs_dir / part)
        # Zensical builds only into a folder within its project: here, then moved
        built = Path(tmp) / "site"
        config_file = Path(tmp) / "zensical.toml"
        config_file.write_text(to_toml(help_config(config, docs_dir, built, version)), encoding="utf-8")
        cmd = [sys.executable, "-m", "zensical", "build", "--clean", "-f", str(config_file)]
        subprocess.run(cmd + (["--strict"] if strict else []), check=True, cwd=tmp)
        if found := outside_resources(built):
            raise SystemExit("The help would load from outside the web app:\n" + "\n".join(found))
        palettes = config["project"]["theme"]["palette"]
        for page in built.rglob("*.html"):
            try:
                text = follow_the_app(page.read_text(encoding="utf-8"), palettes)
            except ValueError as exc:
                raise SystemExit(f"{page.relative_to(built)}: {exc}") from exc
            page.write_text(text, encoding="utf-8")
        shutil.rmtree(site_dir, ignore_errors=True)
        shutil.copytree(built, site_dir)


if __name__ == "__main__":
    args = sys.argv[1:]
    strict = "--strict" in args
    version = "dev"
    if "--version" in args:
        at = args.index("--version")
        version = args[at + 1]
        del args[at:at + 2]
    args = [a for a in args if a != "--strict"]
    build(Path(args[0]) if args else HERE.parent / "help", strict=strict, version=version)
