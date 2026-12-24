"""The language of the web UI, and dates, times and numbers as is usual in it.

The texts in the code are the English ones. A translation is a file,
``translations/<language>/LC_MESSAGES/messages.po``; adding that file adds the
language. It is read as it is, once per process, so there is nothing to compile. A text
without a translation shows in English.

A browser that chose a language carries it in a cookie, so everyone in the house can have
their own; until then the language is the first one of the browser that there is. Outside a
request, as in the emails and the log, everything is in English.

``_`` and ``ngettext`` are for Python, and ``N_`` marks a text in a constant, which ``_``
translates where it is shown; templates have them too, with ``{% trans %}``, and
scripts through ``static/js/i18n.js``, which gets the texts of the scripts from
``script_texts()``.
"""

import io
from datetime import date, datetime
from functools import cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import flask_babel
from babel import Locale
from babel.dates import format_date, format_time, get_day_names
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from babel.numbers import format_decimal
from babel.support import Translations
from flask import Blueprint, current_app, has_request_context, redirect, request, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.routing import RequestRedirect

from web.redirects import local_path

FOLDER = Path(__file__).parent / "translations"
ENGLISH = "en"
COOKIE = "language"
_YEAR = 365 * 24 * 3600

bp = Blueprint("language", __name__)

_ = flask_babel.gettext
ngettext = flask_babel.ngettext


def N_(text: str) -> str:  # noqa: N802 - the name gettext uses for a text translated later
    return text


def _file(code: str) -> Path:
    return FOLDER / code / "LC_MESSAGES" / "messages.po"


@cache
def languages() -> dict[str, str]:
    """The languages there are, by code, each with its name in that language."""
    codes = [ENGLISH, *sorted(p.parts[-3] for p in FOLDER.glob("*/LC_MESSAGES/messages.po"))]
    return {code: _name(Locale.parse(code)) for code in codes}


def _name(locale: Locale) -> str:
    name = locale.get_display_name(locale)
    return name[:1].upper() + name[1:]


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


@cache
def _catalog(code: str):
    if code == ENGLISH:
        return None
    with _file(code).open("rb") as file:
        return read_po(file, locale=code)


class _Domain(flask_babel.Domain):
    """Reads the translations from the ``.po`` files themselves."""

    def get_translations(self):
        code = language()
        if code not in self.cache:
            self.cache[code] = _load(code)
        return self.cache[code]


def _load(code: str) -> Translations:
    catalog = _catalog(code)
    if catalog is None:
        return Translations()
    compiled = io.BytesIO()
    write_mo(compiled, catalog)     # leaves out what has no translation
    compiled.seek(0)
    return Translations(compiled)


@cache
def _script_texts(code: str) -> dict:
    catalog = _catalog(code)
    if catalog is None:
        return {}
    texts = {}
    for message in catalog:
        used_in_script = any(file.endswith(".js") for file, _line in message.locations)
        if not message.id or not used_in_script:
            continue
        plural = isinstance(message.id, tuple)
        if all(message.string) if plural else message.string:
            texts[message.id[0] if plural else message.id] = message.string
    # Which plural form a number takes, for 0 to 199: from there on it goes by the last two
    # digits, in every language gettext knows
    form = _load(code).plural
    return {"texts": texts, "forms": [form(n) for n in range(200)]}


def script_texts() -> dict:
    """The translations of the texts in the scripts, for ``static/js/i18n.js``."""
    return _script_texts(language())


# --- dates, times and numbers -------------------------------------------------


def moment(local: datetime, seconds: bool = False) -> str:
    """A date and time. In English as 2027-03-14 21:40, which cannot be mistaken for
    another day; in another language as is usual there."""
    code = language()
    if code == ENGLISH:
        return local.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")
    time = format_time(local.timetz().replace(tzinfo=None), "medium" if seconds else "short",
                       locale=code)
    return f"{day(local.date())} {time}"


def day(value: date | str) -> str:
    """A date, or a text such as 2027-03-14, as ``moment`` shows its date."""
    if isinstance(value, str):
        value = date.fromisoformat(value)
    code = language()
    return value.isoformat() if code == ENGLISH else format_date(value, "medium", locale=code)


def weekday(day: int, short: bool = False) -> str:
    """The name of a day of the week, counted from Monday as 0."""
    return get_day_names("abbreviated" if short else "wide", locale=language())[day]


def number(value: float, decimals: int = 0) -> str:
    """A number, with the marks for thousands and decimals of the language."""
    pattern = "#,##0" + ("." + "0" * decimals if decimals else "")
    return format_decimal(value, pattern, locale=language())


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
    app.jinja_env.globals.update(languages=languages, language=language, language_tag=tag,
                                 script_texts=script_texts, weekday=weekday)
    app.register_blueprint(bp)
