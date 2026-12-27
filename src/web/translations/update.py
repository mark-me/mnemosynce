"""Bring the translations up to date with the texts in the code.

Run from the repository, after adding or changing a text of the web UI, or one of the engine that
is sent or shown::

    uv run python src/web/translations/update.py            # every language there is
    uv run python src/web/translations/update.py --add de   # and a new one

Each of the two has its own ``messages.po`` per language (``PARTS``): the engine uses nothing of the
web UI, which takes the engine's texts from there. The script adds the new texts to each file,
without a translation, and takes out the ones that are gone. The translations go
into the file by hand. ``tests/test_translations.py`` fails as long as a Dutch one is missing;
another language may fall behind, and shows the text in English. How much of each language is
translated is what the script ends with.
"""

import argparse
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from babel.messages.catalog import Catalog, Message
from babel.messages.extract import extract_from_dir
from babel.messages.pofile import read_po, write_po

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1]
METHODS = [("**.py", "python"), ("**.js", "javascript"),
           ("templates/**.html", "jinja2"), ("templates/**.txt", "jinja2")]
OPTIONS = {"templates/**.html": {"trimmed": "true", "silent": "false"},
           "templates/**.txt": {"trimmed": "true", "silent": "false"},
           "**.js": {"parse_template_string": True}}
KEYWORDS = {"_": None, "gettext": None, "ngettext": (1, 2), "N_": None}
HEADER = "# {} of Mnemosynce. See \"Languages\" in the developer guide.\n#"


@dataclass(frozen=True)
class Part:
    """A part of Mnemosynce with translations of its own, in its folder ``translations``."""

    package: str
    name: str

    @property
    def folder(self) -> Path:
        return SRC / self.package / "translations"

    def path(self, language: str) -> Path:
        return self.folder / language / "LC_MESSAGES" / "messages.po"

    def languages(self) -> set[str]:
        return {p.parts[-3] for p in self.folder.glob("*/LC_MESSAGES/messages.po")}


WEB, ENGINE = Part("web", "The web UI"), Part("backup_server", "The messages")
PARTS = (WEB, ENGINE)


def texts(part: Part) -> Catalog:
    """Every text of *part* that can be translated, with the files it is in."""
    catalog = Catalog(project="Mnemosynce")
    for file, _line, message, comments, context in extract_from_dir(
            SRC / part.package, METHODS, OPTIONS, KEYWORDS, comment_tags=("i18n:",),
            strip_comment_tags=True,
            directory_filter=lambda folder: Path(folder).name not in ("vendor", "translations")):
        name = (Path("src") / part.package / file).as_posix()
        catalog.add(message, locations=[(name, None)], auto_comments=comments, context=context)
    return catalog


def read(part: Part, language: str) -> Catalog:
    with part.path(language).open("rb") as file:
        return read_po(file, locale=language)


def write(part: Part, language: str, catalog: Catalog) -> None:
    part.path(language).parent.mkdir(parents=True, exist_ok=True)
    file = BytesIO()
    # As Weblate writes it, with a line as long as its text and no empty one at the end: else a
    # translation there would change the whole file, and this script would change it back
    write_po(file, catalog, width=0, sort_by_file=True, ignore_obsolete=True,
             include_lineno=False)
    part.path(language).write_bytes(file.getvalue().rstrip(b"\n") + b"\n")


def is_translated(message: Message) -> bool:
    """Whether a text has its translation, in each plural form, and nobody marked it as doubtful."""
    there = all(message.string) if message.pluralizable else message.string
    return bool(there) and not message.fuzzy


def share(language: str) -> float:
    """How much of the texts in the code is translated, from 0 to 1, of all parts together."""
    wanted = [(part, {m.id for m in texts(part) if m.id}) for part in PARTS]
    done = sum(m.id in ids and is_translated(m)
               for part, ids in wanted if part.path(language).exists()
               for m in read(part, language))
    return done / sum(len(ids) for _, ids in wanted)


def update(part: Part, language: str, found: Catalog) -> int:
    """Bring one language up to date, and tell how many texts lack a translation."""
    if part.path(language).exists():
        catalog = read(part, language)
        created = catalog.creation_date
        # No guesses from texts that look like it: a wrong one would go unnoticed
        catalog.update(found, no_fuzzy_matching=True, update_creation_date=False)
        catalog.creation_date = created
    else:
        catalog = Catalog(
            locale=language, project="Mnemosynce", version=part.name, fuzzy=False,
            msgid_bugs_address="https://github.com/mark-me/mnemosynce/issues",
            last_translator="", language_team="", revision_date="",
            header_comment=HEADER.format(part.name))
        catalog.update(found, no_fuzzy_matching=True)
    write(part, language, catalog)
    return sum(1 for m in catalog if m.id and not is_translated(m))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--add", metavar="LANGUAGE", action="append", default=[],
                        help="a new language by its code, such as de or pt_BR")
    added = set(parser.parse_args().add)
    languages = sorted(WEB.languages() | ENGINE.languages() | added)
    for part in PARTS:
        found = texts(part)
        for language in languages:
            print(f"{part.name}, {language}: {len(found)} texts, "
                  f"{update(part, language, found)} without a translation")
    for language in languages:
        # Rounded down, so 100% is every text
        print(f"{language}: {int(share(language) * 100)}% translated")


if __name__ == "__main__":
    main()
