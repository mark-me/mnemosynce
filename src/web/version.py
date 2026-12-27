"""The version of Mnemosynce, as shown in the web UI."""

import re

# A release: 1.2.3, without a +dev or +test suffix
_RELEASE_RE = re.compile(r"^\d+\.\d+\.\d+$")


def release_url(version: str) -> str | None:
    """The GitHub release page of *version*, or None when it is not a release."""
    if not _RELEASE_RE.match(version):
        return None
    return f"https://github.com/mark-me/mnemosynce/releases/tag/v{version}"
