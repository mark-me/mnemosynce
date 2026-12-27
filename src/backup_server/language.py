"""The language of what Mnemosynce sends, and dates, sizes and numbers as is usual in it.

The texts in the code are the English ones. A translation is a file,
``translations/<language>/LC_MESSAGES/messages.po``, which is read as it is, once per process.
A text without a translation shows in English. A language there is a file for is only used once it
is in ``OFFERED``.

A notification has no reader yet when it is made, so its language is set in the configuration,
as ``language`` (``of_config``). What is made within ``with speaking(code):`` is in that language,
and everything else in English, such as the log and the database. The web UI shows the engine's
messages this way in the language of the page.

``_`` and ``ngettext`` translate, and ``N_`` marks a text in a constant that ``_`` translates
later. The web UI reads its own translations with ``catalog`` and ``translations``.
"""

import io
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from functools import cache
from pathlib import Path

from babel import Locale
from babel.dates import format_date, format_time
from babel.messages.catalog import Catalog
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from babel.numbers import format_decimal
from babel.support import Translations

logger = logging.getLogger(__name__)

FOLDER = Path(__file__).parent / "translations"
ENGLISH = "en"

#: The languages to choose from next to English, each with the first release that has it whole. One
#: goes in when nine tenths of its texts are translated and a second person who speaks it has read
#: them. It never goes out, also when it falls behind: a configuration or a browser can name it.
OFFERED = {"nl": "1.8.0"}

_language: ContextVar[str] = ContextVar("language", default=ENGLISH)


# --- the translations -----------------------------------------------------------


@cache
def languages() -> dict[str, str]:
    """The languages to choose from, by code, each with its name in that language."""
    return {code: _name(Locale.parse(code)) for code in (ENGLISH, *sorted(OFFERED))}


def _name(locale: Locale) -> str:
    name = locale.get_display_name(locale)
    return name[:1].upper() + name[1:]


@cache
def catalog(folder: Path, code: str) -> Catalog | None:
    """The translations into *code* that *folder* has; None when it has none, as for English."""
    if code not in OFFERED:
        return None
    file = folder / code / "LC_MESSAGES" / "messages.po"
    with file.open("rb") as opened:
        return read_po(opened, locale=code)


@cache
def translations(folder: Path, code: str) -> Translations:
    """The translations into *code*, to look texts up in; English when there are none."""
    found = catalog(folder, code)
    if found is None:
        return Translations()
    compiled = io.BytesIO()
    write_mo(compiled, found)     # leaves out what has no translation, or a doubtful one
    compiled.seek(0)
    return Translations(compiled)


# --- which language ---------------------------------------------------------------


def language() -> str:
    """The code of the language in use."""
    return _language.get()


@contextmanager
def speaking(code: str) -> Iterator[None]:
    """Use the language *code* for what is made in this block."""
    before = _language.set(code)
    try:
        yield
    finally:
        _language.reset(before)


def of_config(config) -> str:
    """The language a configuration sets for what is sent: its ``language``.

    English without one. A backup never fails on it: one that does not exist, which the editor
    refuses, is English too, and the log says so.
    """
    code = config.get("language") if isinstance(config, dict) else None
    if code is None:
        return ENGLISH
    if isinstance(code, str) and code in languages():
        return code
    logger.warning("There is no language '%s': what is sent is in English. Set language to one "
                   "of %s", code, ", ".join(languages()))
    return ENGLISH


# --- texts ------------------------------------------------------------------------


def N_(text: str) -> str:  # noqa: N802 - the name gettext uses for a text translated later
    return text


def _(text: str, /, **values) -> str:
    """The text in the language in use, with *values* filled in."""
    found = translations(FOLDER, language()).ugettext(text)
    return found % values if values else found


def ngettext(one: str, more: str, count: int, /, **values) -> str:
    """As ``_``, for a text that depends on a number: ``%(num)s``, unless *values* has it."""
    found = translations(FOLDER, language()).ungettext(one, more, count)
    return found % {"num": number(count), **values}


# --- dates, times, sizes and numbers ------------------------------------------------
# In the language in use, or in *code*


def moment(local: datetime, seconds: bool = False, code: str | None = None) -> str:
    """A date and time. In English as 2027-03-14 21:40, which cannot be mistaken for
    another day; in another language as is usual there."""
    code = code or language()
    if code == ENGLISH:
        return local.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")
    time = format_time(local.timetz().replace(tzinfo=None), "medium" if seconds else "short",
                       locale=code)
    return f"{day(local.date(), code)} {time}"


def unix_moment(seconds: float) -> str:
    """A Unix time as ``moment`` shows it, in the server's time zone, with its abbreviation."""
    local = datetime.fromtimestamp(seconds).astimezone()
    return f"{moment(local)} {local.strftime('%Z')}"


def day(value: date | str, code: str | None = None) -> str:
    """A date, or a text such as 2027-03-14, as ``moment`` shows its date."""
    code = code or language()
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return value.isoformat() if code == ENGLISH else format_date(value, "medium", locale=code)


def number(value: float, decimals: int = 0, code: str | None = None) -> str:
    """A number, with the marks for thousands and decimals of the language."""
    pattern = "#,##0" + ("." + "0" * decimals if decimals else "")
    return format_decimal(value, pattern, locale=code or language())


def size(value: int | None, code: str | None = None) -> str:
    """A size, in powers of 1000 as a disk is sold: ``340 MB``, ``1.2 GB``; ``—`` for none."""
    if value is None:
        return "—"
    amount = float(value)
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if amount < 1000 or unit == "TB":
            break
        amount /= 1000
    if unit == "B":
        return f"{int(amount)} B"
    return f"{number(amount, 1 if amount < 10 else 0, code)} {unit}"
