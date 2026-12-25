"""The web UI serves Bootstrap, its icons and CodeMirror itself, so it works without
internet, and the configuration can be edited also when CodeMirror does not run.

Covers the files of ``static/vendor/libraries.json`` and their checksums, the fonts the
icon stylesheet asks for, ``vendor()`` in templates, and the editor's fallback to a
plain text box. That no page loads anything from outside is in test_web_security.py.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from web.vendor import MANIFEST, libraries, vendor

ROOT = Path(__file__).resolve().parents[1]
VENDOR = MANIFEST.parent
EDITOR_JS = ROOT / "src" / "web" / "static" / "js" / "config_editor.js"


def test_every_library_file_is_there_with_its_checksum():
    result = subprocess.run(
        [sys.executable, str(ROOT / ".github" / "scripts" / "vendor_libraries.py"), "check"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout


def test_no_library_file_is_ignored_by_git():
    files = [str(path.relative_to(ROOT)) for path in VENDOR.rglob("*") if path.is_file()]
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", *files], cwd=ROOT, capture_output=True, text=True,
    )
    assert result.stdout == "", result.stdout


def test_every_library_has_its_license():
    for name, library in libraries().items():
        assert (VENDOR / name / library["version"] / "LICENSE").exists(), name


def test_the_fonts_the_icon_stylesheet_asks_for_are_there():
    icons = libraries()["bootstrap-icons"]
    css = VENDOR / "bootstrap-icons" / icons["version"] / "font" / "bootstrap-icons.min.css"
    fonts = re.findall(r'url\("([^"?]+)', css.read_text(encoding="utf-8"))
    assert fonts
    for font in fonts:
        assert (css.parent / font).exists(), font


def test_vendor_gives_the_address_at_the_listed_version(app):
    with app.test_request_context():
        assert vendor("bootstrap", "dist/css/bootstrap.min.css") == (
            f"/static/vendor/bootstrap/{libraries()['bootstrap']['version']}/dist/css/bootstrap.min.css"
        )


def test_vendor_refuses_a_file_that_is_not_listed(app):
    with app.test_request_context(), pytest.raises(KeyError):
        vendor("bootstrap", "dist/js/bootstrap.js")


@pytest.mark.parametrize("page", ["/config/", "/setup/config"])
def test_the_text_box_is_visible_until_the_editor_is_there(client, page):
    html = client.get(page).get_data(as_text=True)
    textarea = re.search(r"<textarea[^>]*id=\"raw-yaml-input\"[^>]*>", html).group(0)
    assert "d-none" not in textarea


_DOM = """
const hidden = [];
const element = id => ({
  id, value: "tasks: []", className: "",
  classList: { add: cls => hidden.push([id, cls]) },
  addEventListener: () => {}, getAttribute: () => "",
});
globalThis.document = {
  getElementById: element,
  documentElement: { getAttribute: () => "light" },
};
globalThis.location = { search: "?line=12" };
globalThis.MutationObserver = class { observe() {} };
"""


def _run_editor_script(tmp_path, codemirror: str) -> str:
    script = tmp_path / "page.js"
    script.write_text(
        _DOM + codemirror + EDITOR_JS.read_text(encoding="utf-8")
        + "\nconsole.log(JSON.stringify(hidden));\n",
        encoding="utf-8",
    )
    result = subprocess.run(["node", str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_without_codemirror_the_text_box_stays(tmp_path):
    assert _run_editor_script(tmp_path, "") == "[]"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_with_codemirror_the_text_box_makes_way_for_the_editor(tmp_path):
    fake = """
globalThis.CodeMirror = () => ({ on: () => {}, getValue: () => "", setOption: () => {},
  getInputField: () => ({ setAttribute: () => {} }), focus: () => {},
  setCursor: line => hidden.push(["cursor", line]), scrollIntoView: () => {} });
"""
    # ... which opens at the line of the address, counted from 0
    assert _run_editor_script(tmp_path, fake) == '[["raw-yaml-input","d-none"],["cursor",11]]'
