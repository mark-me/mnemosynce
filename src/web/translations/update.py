"""Bring the translations up to date with the texts in the code.

Run from the repository, after adding or changing a text of the web UI::

    uv run python src/web/translations/update.py            # every language there is
    uv run python src/web/translations/update.py --add de   # and a new one

It adds the new texts to each ``messages.po``, without a translation, and takes out the ones
that are gone. The translations go into the file by hand. ``tests/test_translations.py`` fails
as long as one is missing.
"""

import argparse
from pathlib import Path

from babel.messages.catalog import Catalog
from babel.messages.extract import extract_from_dir
from babel.messages.pofile import read_po, write_po

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
WEB = HERE.parent
METHODS = [("**.py", "python"), ("**.js", "javascript"),
           ("templates/**.html", "jinja2")]
OPTIONS = {"templates/**.html": {"trimmed": "true", "silent": "false"},
           "**.js": {"parse_template_string": True}}
KEYWORDS = {"_": None, "gettext": None, "ngettext": (1, 2), "N_": None}
HEADER = "# The web UI of Mnemosynce. See \"Languages\" in the developer guide.\n#"


def texts() -> Catalog:
    """Every text of the web UI that can be translated, with the files it is in."""
    catalog = Catalog(project="Mnemosynce")
    for file, _line, message, comments, context in extract_from_dir(
            WEB, METHODS, OPTIONS, KEYWORDS, comment_tags=("i18n:",), strip_comment_tags=True,
            directory_filter=lambda folder: Path(folder).name not in ("vendor", "translations")):
        name = (Path("src/web") / file).as_posix()
        catalog.add(message, locations=[(name, None)], auto_comments=comments, context=context)
    return catalog


def path(language: str) -> Path:
    return HERE / language / "LC_MESSAGES" / "messages.po"


def read(language: str) -> Catalog:
    with path(language).open("rb") as file:
        return read_po(file, locale=language)


def write(language: str, catalog: Catalog) -> None:
    path(language).parent.mkdir(parents=True, exist_ok=True)
    catalog.header_comment = HEADER
    with path(language).open("wb") as file:
        write_po(file, catalog, width=100, sort_by_file=True, ignore_obsolete=True,
                 include_lineno=False)


def update(language: str, found: Catalog) -> int:
    """Bring one language up to date, and tell how many texts lack a translation."""
    if path(language).exists():
        catalog = read(language)
        created = catalog.creation_date
        # No guesses from texts that look like it: a wrong one would go unnoticed
        catalog.update(found, no_fuzzy_matching=True, update_creation_date=False)
        catalog.creation_date = created
    else:
        catalog = Catalog(
            locale=language, project="Mnemosynce", version="web UI", fuzzy=False,
            msgid_bugs_address="https://github.com/mark-me/mnemosynce/issues",
            last_translator="", language_team="", revision_date="")
        catalog.update(found, no_fuzzy_matching=True)
    write(language, catalog)
    return sum(1 for m in catalog if m.id and not (all(m.string) if m.pluralizable else m.string))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--add", metavar="LANGUAGE", action="append", default=[],
                        help="a new language by its code, such as de or pt_BR")
    found = texts()
    for language in sorted({p.parts[-3] for p in HERE.glob("*/LC_MESSAGES/messages.po")}
                           | set(parser.parse_args().add)):
        print(f"{language}: {len(found)} texts, {update(language, found)} without a translation")


if __name__ == "__main__":
    main()
