"""Links from the web UI to the documentation, and the help it serves.

The image carries the user guide of its own version, built by
``docs-site/build_help.py`` into ``HELP_DIR``, and the web app serves it under
``/help/``, without a login: it is the same guide as on the documentation
site. The help links go there, so they describe the version that runs. Without
that build, as in development before it is built, they go to the published
documentation; ``DOCS_URL`` sends them to another site.
"""

from pathlib import Path

from flask import Blueprint, abort, current_app, redirect, send_from_directory, url_for

# The published documentation, for when the help is not built
DEFAULT_DOCS_URL = "https://mark-me.github.io/mnemosynce/"
# The page /help/ opens: the user guide is the whole help
HELP_HOME = "user/"

bp = Blueprint("help", __name__)


def help_dir() -> Path | None:
    """The folder of the built help, or None when it is not there."""
    folder = current_app.config.get("HELP_DIR")
    if folder and (Path(folder) / HELP_HOME / "index.html").is_file():
        return Path(folder)
    return None


def docs_url(page: str = "user/index", anchor: str | None = None) -> str:
    """The URL of a documentation page, and of a section on it.

    Args:
        page: The page's source path below ``docs-site/docs`` without
            ``.md``, such as ``user/scheduling``; ``index`` is its folder.
        anchor: The id of a heading on the page, as the site makes it from
            the heading's text, such as ``cron-expression-reference``.

    Returns:
        str: The page in the help this app serves, or on ``DOCS_URL`` when
        that is set, or on the published documentation when the help is not
        built; with the anchor.
    """
    base = current_app.config.get("DOCS_URL")
    if not base:
        base = url_for("help.home") if help_dir() else DEFAULT_DOCS_URL
    base = base.rstrip("/") + "/"
    path = page.strip("/")
    path = "" if path == "index" else path.removesuffix("/index")
    url = f"{base}{path}/" if path else base
    return f"{url}#{anchor}" if anchor else url


@bp.route("/help/")
def home():
    """The help opens on the user guide's overview."""
    if help_dir() is None:
        abort(404)
    return redirect(url_for("help.page", path=HELP_HOME))


@bp.route("/help/<path:path>")
def page(path: str):
    """A file of the built help; a folder's ``index.html`` for a page."""
    folder = help_dir()
    if folder is None:
        abort(404)
    if path.endswith("/"):
        path += "index.html"
    elif "." not in path.rsplit("/", 1)[-1]:
        return redirect(url_for("help.page", path=path + "/"))
    # send_from_directory refuses a path outside the folder
    return send_from_directory(folder, path)
