"""The JavaScript and CSS libraries the web UI serves itself, from static/vendor.

``static/vendor/libraries.json`` lists each library with its version and files; the files
are kept under ``vendor/<library>/<version>/``. Templates ask for a file with
``vendor(library, path)``, so a new version is set in one place. The script
``.github/scripts/vendor_libraries.py`` fetches the files and checks their checksums.
"""

import json
from functools import cache
from pathlib import Path

from flask import url_for

MANIFEST = Path(__file__).parent / "static" / "vendor" / "libraries.json"


@cache
def libraries() -> dict:
    """The libraries of ``libraries.json``, read once."""
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def vendor(library: str, path: str) -> str:
    """The address of *path* in *library*, at the version in ``libraries.json``.

    Raises:
        KeyError: When the library, or that file of it, is not listed.
    """
    entry = libraries()[library]
    if path not in entry["files"]:
        raise KeyError(f"{library} has no file {path!r} in libraries.json")
    return url_for("static", filename=f"vendor/{library}/{entry['version']}/{path}")
