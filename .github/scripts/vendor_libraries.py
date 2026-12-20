"""Fetches or checks the JavaScript and CSS libraries the web UI serves itself.

The libraries are listed in src/web/static/vendor/libraries.json: per library its npm name,
version, the address it is published at, and each file with its SHA-384 checksum, as in a
script's integrity attribute. The files are kept under vendor/<library>/<version>/, at the same
paths as in the published package, so the addresses inside a stylesheet (such as the icon
fonts) work unchanged.

    vendor_libraries.py check     every listed file is there and has its checksum (exit 1 if not)
    vendor_libraries.py fetch     download every listed file, and check it

To update a library: change its version and source in libraries.json, run `fetch`, and copy the
checksums it prints for files that differ into libraries.json after looking at the change.
"""

import base64
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[2] / "src" / "web" / "static" / "vendor"
MANIFEST = VENDOR / "libraries.json"


def load() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def integrity(data: bytes) -> str:
    """The checksum of *data* in the form of an integrity attribute."""
    return "sha384-" + base64.b64encode(hashlib.sha384(data).digest()).decode()


def files(libraries: dict):
    """Each listed file: its library, its address, its path, its checksum and where it is kept.

    A library whose published files hold no license file names one of its own under ``license``.
    """
    for name, library in libraries.items():
        folder = VENDOR / name / library["version"]
        for path, checksum in library["files"].items():
            yield name, library["source"] + path, path, checksum, folder / path
        if "license" in library:
            license_ = library["license"]
            yield name, license_["source"], "LICENSE", license_["checksum"], folder / "LICENSE"


def check() -> int:
    wrong = []
    for name, _address, path, checksum, local in files(load()):
        if not local.exists():
            wrong.append(f"{name}: {path} is missing")
        elif integrity(local.read_bytes()) != checksum:
            wrong.append(f"{name}: {path} does not have its checksum")
    for line in wrong:
        print(line)
    if not wrong:
        print("Every library file is there, with its checksum.")
    return 1 if wrong else 0


def fetch() -> int:
    wrong = []
    for name, address, path, checksum, local in files(load()):
        with urllib.request.urlopen(address, timeout=30) as response:
            data = response.read()
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        if integrity(data) != checksum:
            wrong.append(f"{name}: {path} has {integrity(data)}")
    for line in wrong:
        print(line)
    return 1 if wrong else 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command not in ("check", "fetch"):
        print(__doc__)
        sys.exit(2)
    sys.exit(check() if command == "check" else fetch())
