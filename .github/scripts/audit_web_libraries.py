"""Checks the JavaScript and CSS libraries the web UI serves for known vulnerabilities.

Dependabot and Trivy only see package files, not the libraries kept under
src/web/static/vendor. This reads their names and versions from vendor/libraries.json, writes
them as a package.json, and asks npm audit about them.

Only advisories for the libraries themselves count. Their own dependencies are what npm would
install for Node, not what the browser loads: a library's browser build bundles what it needs.

Exits with 1 when a library the web UI serves has a vulnerability of moderate severity or
worse, listing it; with 0 otherwise.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[2] / "src" / "web" / "static" / "vendor" / "libraries.json"

FAILING = {"moderate", "high", "critical"}


def libraries() -> dict[str, str]:
    """The libraries the web UI serves, by npm name, with their version."""
    listed = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {name: library["version"] for name, library in listed.items()}


def audit(found: dict[str, str]) -> dict:
    """npm audit's report for these libraries at these versions."""
    with tempfile.TemporaryDirectory() as folder:
        package = {"name": "web-libraries", "version": "1.0.0", "private": True, "dependencies": found}
        Path(folder, "package.json").write_text(json.dumps(package))
        subprocess.run(
            ["npm", "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=folder,
            check=True,
            capture_output=True,
        )
        report = subprocess.run(["npm", "audit", "--json"], cwd=folder, capture_output=True, text=True)
        return json.loads(report.stdout)


def main() -> int:
    found = libraries()
    if not found:
        print(f"No libraries listed in {MANIFEST}")
        return 1
    for name, version in sorted(found.items()):
        print(f"{name}@{version}")

    vulnerable = []
    for name, entry in audit(found)["vulnerabilities"].items():
        advisories = [via for via in entry["via"] if isinstance(via, dict)]
        if name not in found or not advisories:
            print(f"(a dependency for Node, not in the browser files: {name}, {entry['severity']})")
            continue
        for advisory in advisories:
            if advisory["severity"] in FAILING:
                vulnerable.append(
                    f"{name}@{found[name]}: {advisory['severity']} - {advisory['title']} ({advisory['url']})"
                )

    for line in vulnerable:
        print(f"VULNERABLE {line}")
    return 1 if vulnerable else 0


if __name__ == "__main__":
    sys.exit(main())
