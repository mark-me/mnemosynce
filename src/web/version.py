"""The version of Mnemosynce, as shown in the web UI."""

import os
import re
from importlib import metadata

# The distribution name in pyproject.toml
_DISTRIBUTION = "backup-server"
# A release: 1.2.3, without a +dev or +test suffix
_RELEASE_RE = re.compile(r"^\d+\.\d+\.\d+$")


def app_version() -> str:
    """The running version.

    The Docker image gets it from the build as ``APP_VERSION``: the tag for a
    release, such as ``0.4.1``, or the last tag with the commit for a build
    of a branch, such as ``0.4.1+dev.3.abcd1234``. Without it, as when run
    from a checkout, it is the version of the installed package, and ``dev``
    when that is not installed either.
    """
    version = os.getenv("APP_VERSION", "").strip()
    if version and version != "dev":
        return version
    try:
        return metadata.version(_DISTRIBUTION)
    except metadata.PackageNotFoundError:
        return "dev"


def release_url(version: str) -> str | None:
    """The GitHub release page of *version*, or None when it is not a release."""
    if not _RELEASE_RE.match(version):
        return None
    return f"https://github.com/mark-me/mnemosynce/releases/tag/v{version}"
