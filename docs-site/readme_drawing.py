"""Make the drawing of how a backup works for the README, from the one on the home page.

GitHub shows an SVG in a README only as a picture of its own, which cannot use the stylesheet or
the theme of the site. This takes the drawing out of ``docs/index.md`` and its colours out of
``docs/stylesheets/home.css``, and writes it for the light and the dark theme to
``assets/images/how-a-backup-works-<theme>.svg``::

    uv run python docs-site/readme_drawing.py

Run it after a change of the drawing: ``tests/test_docs.py`` fails until the pictures fit.
"""

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGES = HERE.parent / "assets" / "images"

#: What the variables of the site's theme are on GitHub
THEMES = {
    "light": {"--md-default-fg-color--light": "#59636e",
              "--md-default-fg-color--lighter": "#d1d9e0",
              "--md-code-bg-color": "#f6f8fa", "--md-typeset-color": "#1f2328"},
    "dark": {"--md-default-fg-color--light": "#9198a1",
             "--md-default-fg-color--lighter": "#3d444d",
             "--md-code-bg-color": "#151b23", "--md-typeset-color": "#f0f6fc"},
}
_FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"


def drawings() -> dict[Path, str]:
    """The pictures: the path of each, with its SVG."""
    page = (HERE / "docs" / "index.md").read_text(encoding="utf-8")
    parts = re.search(r"<defs>.*?</defs>", page, re.S)[0]
    size, label, wide = re.search(
        r'<svg class="drawing drawing-wide" viewBox="([^"]+)" role="img" aria-label="([^"]+)">'
        r"(.*?)</svg>", page, re.S).groups()
    css = (HERE / "docs" / "stylesheets" / "home.css").read_text(encoding="utf-8")
    rules = "\n".join(re.findall(r"^\.d-[^{]+\{[^}]*\}", css, re.M))
    result = {}
    for theme, colours in THEMES.items():
        style = re.sub(r"var\((--[\w-]+)\)", lambda name, colours=colours: colours[name[1]], rules)
        result[IMAGES / f"how-a-backup-works-{theme}.svg"] = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{size}" role="img" '
            f'aria-label="{label}" font-family="{_FONT}">\n<style>\n{style}\n</style>\n'
            f"{parts}{wide}</svg>\n")
    return result


if __name__ == "__main__":
    for path, svg in drawings().items():
        path.write_text(svg, encoding="utf-8")
        print(path.relative_to(HERE.parent))
