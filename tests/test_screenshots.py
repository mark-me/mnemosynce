"""The screenshots of the web UI in the user guide fit the guide.

``docs-site/screenshots.py`` makes them; it needs a browser, so it runs by
hand. These checks run with the tests: every screenshot the guide shows is
there in both themes, each is shown, the script makes each one, and together
they stay within the size the help in the image allows.
"""

from __future__ import annotations

import re
from pathlib import Path

DOCS = Path(__file__).parent.parent / "docs-site"
SCREENS = DOCS / "docs" / "images" / "screens"
SCRIPT = DOCS / "screenshots.py"
SHOWN = re.compile(r"!\[[^\]]+\]\((?:\.\./)+images/screens/([a-z-]+)-(light|dark)\.webp"
                   r"#only-(light|dark)\)\{ \.screenshot loading=lazy \}")


def _shown() -> list[tuple[str, str, str, str]]:
    found = []
    for page in sorted((DOCS / "docs" / "user").rglob("*.md")):
        for match in SHOWN.finditer(page.read_text(encoding="utf-8")):
            found.append((page.name, *match.groups()))
    return found


def _made() -> set[str]:
    """The screens the script makes, by name."""
    script = SCRIPT.read_text(encoding="utf-8")
    screens = re.findall(r'Screen\("([a-z-]+)"((?:(?!Screen\().)*)', script, re.DOTALL)
    return {name for name, rest in screens if "picture=False" not in rest}


def test_every_screenshot_shown_is_there_in_its_theme():
    shown = _shown()
    assert shown, "the user guide shows no screenshot"
    for page, name, theme, only in shown:
        assert theme == only, f"{page}: {name}-{theme} is shown in the {only} theme"
        assert (SCREENS / f"{name}-{theme}.webp").is_file(), f"{page}: {name}-{theme} is missing"


def test_each_screenshot_is_shown_in_both_themes_next_to_each_other():
    for page in sorted((DOCS / "docs" / "user").rglob("*.md")):
        lines = page.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if match := SHOWN.fullmatch(line):
                name, theme, _ = match.groups()
                if theme == "light":
                    dark = SHOWN.fullmatch(lines[i + 1]) if i + 1 < len(lines) else None
                    assert dark and dark.groups()[:2] == (name, "dark"), \
                        f"{page.name}: {name}-light is not followed by {name}-dark"


def test_every_screenshot_is_shown_and_made_by_the_script():
    files = {p.name for p in SCREENS.glob("*")}
    shown = {f"{name}-{theme}.webp" for _, name, theme, _ in _shown()}
    made = {f"{name}-{theme}.webp" for name in _made() for theme in ("light", "dark")}
    assert files == shown, f"not shown: {sorted(files - shown)}; missing: {sorted(shown - files)}"
    assert made == files, f"not made by the script: {sorted(files - made)}; " \
                          f"made but not kept: {sorted(made - files)}"


def test_the_screenshots_stay_within_the_size_limit():
    limit = int(re.search(r"^MAX_TOTAL = (\d+) \* 1024 \* 1024$", SCRIPT.read_text(),
                          re.MULTILINE).group(1)) * 1024 * 1024
    total = sum(p.stat().st_size for p in SCREENS.glob("*.webp"))
    assert total <= limit, f"the screenshots take {total} bytes, more than {limit}"


def test_the_help_holds_the_stylesheet_and_the_script_of_the_screenshots():
    help_parts = (DOCS / "build_help.py").read_text()
    site = (DOCS / "zensical.toml").read_text()
    assert '"stylesheets"' in help_parts and '"javascripts"' in help_parts
    assert '"stylesheets/screenshots.css?' in site
    assert 'extra_javascript = ["javascripts/zoom.js?' in site
    assert (DOCS / "docs" / "stylesheets" / "screenshots.css").is_file()
    assert (DOCS / "docs" / "javascripts" / "zoom.js").is_file()
