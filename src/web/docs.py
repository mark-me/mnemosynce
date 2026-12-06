"""Links from the web UI to the documentation site."""

from flask import current_app

# The published documentation; DOCS_URL in the config overrides it
DEFAULT_DOCS_URL = "https://mark-me.github.io/mnemosynce/"


def docs_url(page: str = "user/index", anchor: str | None = None) -> str:
    """The URL of a documentation page, and of a section on it.

    Args:
        page: The page's source path below ``docs-site/docs`` without
            ``.md``, such as ``user/scheduling``; ``index`` is its folder.
        anchor: The id of a heading on the page, as the site makes it from
            the heading's text, such as ``cron-expression-reference``.

    Returns:
        str: The page's URL on the documentation site, with the anchor.
    """
    base = (current_app.config.get("DOCS_URL") or DEFAULT_DOCS_URL).rstrip("/") + "/"
    path = page.strip("/")
    path = "" if path == "index" else path.removesuffix("/index")
    url = f"{base}{path}/" if path else base
    return f"{url}#{anchor}" if anchor else url
