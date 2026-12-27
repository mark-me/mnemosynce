"""The version of Mnemosynce, for the web UI and for what an export says it was made with."""

import os
from importlib import metadata

# The distribution name in pyproject.toml
_DISTRIBUTION = "backup-server"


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
