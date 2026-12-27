"""The language of the web UI, and dates, times and numbers as is usual in it.

The texts in the code are the English ones. A translation is a file,
``translations/<language>/LC_MESSAGES/messages.po``. It is read as it is, once per process,
so there is nothing to compile. A text without a translation shows in English. Which of the
languages can be chosen is in ``backup_server.language.OFFERED``.

A browser that chose a language carries it in a cookie, so everyone in the house can have
their own; until then the language is the first one of the browser that there is. Outside a
request, as in the log, everything is in English. What is sent has a language of its own, and what
the engine says its own translations: ``backup_server.language``, which also reads the files.

``_`` and ``ngettext`` are for Python, and ``N_`` marks a text in a constant, which ``_``
translates where it is shown; templates have them too, with ``{% trans %}``, and
scripts through ``static/js/i18n.js``, which gets the texts of the scripts from
``script_texts()``.
"""

from datetime import date, datetime
from functools import cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import flask_babel
from babel.dates import get_day_names
from flask import Blueprint, current_app, has_request_context, redirect, request, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.routing import RequestRedirect

from backup_server import language as engine
from web.redirects import local_path

FOLDER = Path(__file__).parent / "translations"
ENGLISH = engine.ENGLISH
COOKIE = "language"
_YEAR = 365 * 24 * 3600

bp = Blueprint("language", __name__)

_ = flask_babel.gettext
ngettext = flask_babel.ngettext


def N_(text: str) -> str:  # noqa: N802 - the name gettext uses for a text translated later
    return text


def languages() -> dict[str, str]:
    """The languages to choose from, by code, each with its name in that language."""
    return engine.languages()


def tag(code: str) -> str:
    """The code as HTML and browsers write it: ``pt-BR`` for ``pt_BR``."""
    return code.replace("_", "-")


def _select() -> str:
    """The language of this request: the chosen one, or else the browser's."""
    if not has_request_context():
        return ENGLISH
    chosen = request.cookies.get(COOKIE)
    if chosen in languages():
        return chosen
    # The first one asked for that there is: as asked, or else in another country's version
    for asked in request.accept_languages.values():
        main = asked.split("-")[0].lower()
        near = [code for code in languages() if code.split("_")[0] == main]
        if near:
            return next((code for code in near if tag(code).lower() == asked.lower()), near[0])
    return ENGLISH


def language() -> str:
    """The code of the language in use; English outside a request."""
    return str(flask_babel.get_locale() or ENGLISH)


class _Domain(flask_babel.Domain):
    """Reads the translations from the ``.po`` files themselves."""

    def get_translations(self):
        code = language()
        if code not in self.cache:
            self.cache[code] = engine.translations(FOLDER, code)
        return self.cache[code]


@cache
def _script_texts(code: str) -> dict:
    catalog = engine.catalog(FOLDER, code)
    if catalog is None:
        return {}
    texts = {}
    for message in catalog:
        used_in_script = any(file.endswith(".js") for file, _line in message.locations)
        if not message.id or not used_in_script or message.fuzzy:
            continue
        plural = isinstance(message.id, tuple)
        if all(message.string) if plural else message.string:
            texts[message.id[0] if plural else message.id] = message.string
    # Which plural form a number takes, for 0 to 199: from there on it goes by the last two
    # digits, in every language gettext knows
    form = engine.translations(FOLDER, code).plural
    return {"texts": texts, "forms": [form(n) for n in range(200)]}


def script_texts() -> dict:
    """The translations of the texts in the scripts, for ``static/js/i18n.js``."""
    return _script_texts(language())


# --- dates, times and numbers -------------------------------------------------


def moment(local: datetime, seconds: bool = False) -> str:
    """A date and time, as ``backup_server.language.moment``, in the language of the page."""
    return engine.moment(local, seconds, language())


def day(value: date | str) -> str:
    """A date, or a text such as 2027-03-14, as ``moment`` shows its date."""
    return engine.day(value, language())


def weekday(day: int, short: bool = False) -> str:
    """The name of a day of the week, counted from Monday as 0."""
    return get_day_names("abbreviated" if short else "wide", locale=language())[day]


def number(value: float, decimals: int = 0) -> str:
    """A number, with the marks for thousands and decimals of the language."""
    return engine.number(value, decimals, language())


# --- choosing one --------------------------------------------------------------


def _page(path: str | None) -> str:
    """The address of the page at *path*, made anew from the routes of the app, or that of
    the first page when *path* is no page to show."""
    if path := local_path(path):
        parts = urlsplit(path)
        try:
            endpoint, values = current_app.url_map.bind("").match(parts.path, method="GET")
            query = urlencode(parse_qsl(parts.query))
            return url_for(endpoint, **values) + (f"?{query}" if query else "")
        except (HTTPException, RequestRedirect):
            pass
    return url_for("main.index")


@bp.route("/language", methods=["POST"])
def choose():
    """Keep the chosen language in this browser, and show the page again. Without a login:
    the login page has the choice too."""
    response = redirect(_page(request.form.get("next")))
    code = request.form.get("language")
    if code in languages():
        response.set_cookie(COOKIE, code, max_age=_YEAR, samesite="Lax", httponly=True,
                            secure=request.is_secure)
    return response


def init_language(app) -> None:
    """Translate every page of *app*, and give the templates what they need for it."""
    babel = flask_babel.Babel(app, locale_selector=_select, default_locale=ENGLISH)
    babel.domain_instance = _Domain()
    # The line breaks and indentation of a template are not part of its texts
    app.jinja_env.policies["ext.i18n.trimmed"] = True
    app.jinja_env.filters.update(number=number, day=day)
    app.jinja_env.globals.update(languages=languages, message_languages=engine.languages,
                                 language=language, language_tag=tag,
                                 script_texts=script_texts, weekday=weekday)
    app.register_blueprint(bp)
