"""The languages of the web UI: every text can be translated and has its Dutch, another language
may fall behind and is offered once it is nearly whole, the language is the browser's until one is
chosen, and dates and numbers are as is usual in it."""
import ast
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tomllib
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest
from babel.messages.catalog import Catalog
from flask import render_template_string
from jinja2 import Environment, nodes

from backup_server import language as engine
from backup_server.config_file import language_errors
from tests.helpers import COMPLETE
from web import i18n
from web.clock import show, show_time
from web.dashboard_data import format_bytes

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / "src" / "web"
TEMPLATES = WEB / "templates" / "web"
EMAILS = REPO / "src" / "backup_server" / "templates"

_spec = importlib.util.spec_from_file_location("update", WEB / "translations" / "update.py")
update = importlib.util.module_from_spec(_spec)
sys.modules["update"] = update     # its dataclass looks itself up
_spec.loader.exec_module(update)

ALL_TEXTS = {part: update.texts(part) for part in update.PARTS}
TRANSLATED = [(part, language) for part in update.PARTS for language in sorted(part.languages())]
each_translation = pytest.mark.parametrize(
    "part, language", TRANSLATED, ids=lambda value: getattr(value, "package", value))

# The same in every language: names, and the examples in empty fields
NAMES = {"Mnemosynce", "crontab.guru", "SSH — @", "backup_config.yml",
         "me", "laptop", "nas", "home/me", "data/photos", "mnt/backup",
         "Mnemosynce — 8px",     # the title, and a style that a block of the layout sets
         "backup-server/laptop", "user@host", "you@example.com"}


@pytest.fixture
def dutch(app):
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        yield


# --- every text has its translation ----------------------------------------------


def _forms(message) -> list[tuple[str, str]]:
    """Each English text of a message with its translation, per plural form that has one."""
    if not message.pluralizable:
        return [(message.id, message.string)] if message.string else []
    return [(message.id[-1], form) for form in message.string if form]


def test_the_web_ui_and_the_engine_have_the_same_languages():
    """One that only the web UI has would show the engine's messages in English."""
    assert update.WEB.languages() == update.ENGINE.languages() != set()


@each_translation
def test_every_text_is_in_the_file(part, language):
    """A missing one? ``uv run python src/web/translations/update.py`` adds it to the files of
    every language, where it can stay without a translation if it is not one of ``COMPLETE``."""
    catalog = update.read(part, language)
    wanted, there = ({m.id for m in c if m.id} for c in (ALL_TEXTS[part], catalog))
    assert wanted - there == set(), "not in the file"
    assert there - wanted == set(), "no longer in the code"
    assert [m.id for m in ALL_TEXTS[part] if m.id
            # A long one is on more lines in the file
            and " ".join(m.auto_comments) != " ".join(catalog[m.id].auto_comments)
            ] == [], "an explanation changed"


def test_a_translator_sees_the_explanation_of_a_text():
    """Written next to the text, as ``i18n:``, in a template, a script and Python."""
    web, messages = (ALL_TEXTS[part] for part in update.PARTS)
    assert web["Pin"].auto_comments == ["a button: keep this snapshot until you unpin it"]
    assert web["before"].auto_comments == ["a link to a folder in the older of two snapshots"]
    assert web["exists"].auto_comments == ["after the name of a folder: the folder is there"]
    assert "three letters" in messages["Bak"].auto_comments[0]


@pytest.mark.parametrize("language", COMPLETE)
@pytest.mark.parametrize("part", update.PARTS, ids=lambda part: part.package)
def test_every_text_is_translated(part, language):
    assert [m.id for m in update.read(part, language)
            if m.id and not update.is_translated(m)] == []


def _damaged(catalog) -> list:
    """The texts whose translation lost a value or markup, or has one too many."""
    keep = re.compile(r"%\(\w+\)s|</?[a-z][^>]*>|%(?!\()")
    return [m.id for m in catalog if m.id for english, form in _forms(m)
            if set(keep.findall(english)) != set(keep.findall(form))]


@each_translation
def test_a_translation_keeps_the_values_and_the_markup(part, language):
    assert _damaged(update.read(part, language)) == []


# --- a language that is not complete ----------------------------------------------


def _too_early(offered: dict[str, str], version: str) -> list[str]:
    """The languages that are to come with a release after *version* and are not ready for it."""
    def order(release: str) -> list[int]:
        return [int(number) for number in release.split(".")]

    return [code for code, since in offered.items()
            if order(since) > order(version) and update.share(code) < 0.9]


def test_a_language_is_offered_once_nine_tenths_is_translated():
    """Only until its release: after that it stays, however far it falls behind."""
    version = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
    assert _too_early(engine.OFFERED, version) == []


def test_a_language_that_is_offered_stays():
    """One that was in a release is in this list for good."""
    assert {"nl"} <= set(engine.OFFERED)
    for code in engine.OFFERED:
        assert all(part.path(code).exists() for part in update.PARTS)


@pytest.fixture
def german(monkeypatch, tmp_path):
    """German files with every text and a few translations, one of them doubtful."""
    monkeypatch.setattr(update, "SRC", tmp_path)
    monkeypatch.setattr(i18n, "FOLDER", update.WEB.folder)
    monkeypatch.setattr(engine, "FOLDER", update.ENGINE.folder)
    caches = (engine.languages, engine.catalog, engine.translations, i18n._script_texts)
    for part in update.PARTS:
        catalog = Catalog(locale="de")
        for message in ALL_TEXTS[part]:
            if message.id:
                catalog.add(message.id, locations=message.locations)
        for text, translation in {"Restore": "Wiederherstellen", "Daily": "Täglich",
                                  "Searching…": "Suche…"}.items():
            if text in catalog:
                catalog[text].string = translation
        if "Daily" in catalog:
            catalog["Daily"].flags.add("fuzzy")
        if "Searching…" in catalog:
            catalog["Searching…"].flags.add("fuzzy")
        update.write(part, "de", catalog)
    for one in caches:
        one.cache_clear()
    yield
    for one in caches:
        one.cache_clear()


def test_a_language_that_is_not_offered_cannot_be_chosen(client, german):
    client.post("/language", data={"language": "de"})
    assert client.get_cookie("language") is None
    page = client.get("/snapshots/", headers={"Accept-Language": "de"})
    assert _language(page) == "en" and "Deutsch" not in page.text
    assert engine.of_config({"language": "de"}) == "en"
    assert language_errors({"language": "de"})


def test_what_a_language_misses_shows_in_english(client, app, german, monkeypatch):
    monkeypatch.setitem(engine.OFFERED, "de", "1.0.0")
    engine.languages.cache_clear()
    assert engine.of_config({"language": "de"}) == "de" and not language_errors({"language": "de"})
    page = client.get("/snapshots/", headers={"Accept-Language": "de"})
    assert _language(page) == "de" and "Deutsch" in page.text and "Snapshots" in page.text
    with app.test_request_context(headers={"Accept-Language": "de"}):
        assert i18n._("Restore") == "Wiederherstellen"
        assert i18n._("Daily") == "Daily", "a doubtful one counts as missing"
        assert i18n.ngettext("%(num)s snapshot", "%(num)s snapshots", 2) == "2 snapshots"
        assert i18n.script_texts()["texts"] == {}


def test_a_language_is_too_early_until_its_release(german, monkeypatch):
    monkeypatch.setattr(update, "texts", ALL_TEXTS.get)
    assert 0 < update.share("de") < 0.1
    assert _too_early({"de": "1.10.0"}, "1.9.0") == ["de"]
    assert _too_early({"de": "1.10.0"}, "1.10.0") == []
    assert _too_early({"de": "1.10.0", "fr": "1.11.0"}, "1.10.0") == ["fr"], "without a file"


def test_a_file_is_written_as_weblate_does(german):
    """A line is not wrapped, or each translation there would change the whole file."""
    catalog = Catalog(locale="de", header_comment="# Translated by somebody")
    catalog.add("A long text " * 20, "Ein langer Text " * 20)
    update.write(update.WEB, "de", catalog)
    written = update.WEB.path("de").read_text(encoding="utf-8")
    assert f'msgstr "{"Ein langer Text " * 20}"\n' in written
    assert written.startswith("# Translated by somebody\n"), "who is named in it stays"
    assert written.endswith('"\n') and not written.endswith("\n\n")


def test_a_damaged_translation_is_found_in_a_language_that_is_not_complete():
    catalog = Catalog(locale="de")
    catalog.add("Restore %(name)s", "Wiederherstellen")
    catalog.add("Keep <b>it</b>", "Behalten")
    catalog.add("Of %(name)s", "Von %(name)s")
    catalog.add("Not yet %(name)s")
    catalog.add(("%(num)s day", "%(num)s days"), ("%(num)s Tag", ""))
    assert _damaged(catalog) == ["Restore %(name)s", "Keep <b>it</b>"]


# --- every text can be translated ------------------------------------------------


class _Texts(HTMLParser):
    """The texts of a page that someone reads or hears."""

    def __init__(self, html: str):
        super().__init__()
        self.found, self._code = [], False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self._code = tag in ("script", "style")
        self.found += [v for k, v in attrs
                       if v and k in ("title", "aria-label", "placeholder", "alt", "data-details")]

    def handle_endtag(self, tag):
        self._code = False

    def handle_data(self, data):
        if not self._code:
            self.found.append(data)


def _plain_texts(source: str) -> list[str]:
    """What of a template cannot be translated: text outside ``{{ _() }}`` and
    ``{% trans %}``, and text in quotes that a ``{{ }}`` puts on the page as it is."""
    html = re.sub(r"{#.*?#}|{%-?\s*trans\b.*?endtrans\s*-?%}", "", source, flags=re.S)
    html = re.sub(r"{%.*?%}|{{.*?}}", "", html, flags=re.S)
    found = [" ".join(t.split()) for t in _Texts(html).found if re.search(r"[^\W\d_]{2}", t)]

    tree = Environment(extensions=["jinja2.ext.i18n"]).parse(source)

    def shown(node):
        if isinstance(node, nodes.Const):
            yield node.value
        elif isinstance(node, nodes.CondExpr):
            yield from shown(node.expr1)
            yield from shown(node.expr2) if node.expr2 else ()
        elif isinstance(node, (nodes.Concat, nodes.Add)):
            for child in node.iter_child_nodes():
                yield from shown(child)

    for output in tree.find_all(nodes.Output):
        for node in output.nodes:
            found += [t for t in shown(node)
                      if isinstance(t, str) and re.search(r"^\s*[A-Z][a-z]|[a-z] [a-z]", t)]
    # What is given to a macro that shows it, such as a hint
    for call in tree.find_all(nodes.Call):
        if isinstance(call.node, nodes.Getattr) and call.node.attr in ("hint", "help_link"):
            # The word and its hint; the title of a link
            shows = call.args[:2] if call.node.attr == "hint" else call.args[2:]
            found += [a.value for a in shows if isinstance(a, nodes.Const)]
    return [t for t in found if t.strip(" -—·/") not in NAMES]


@pytest.mark.parametrize("page", sorted(p.name for p in TEMPLATES.glob("*.html")))
def test_a_page_has_no_text_that_cannot_be_translated(page):
    found = _plain_texts((TEMPLATES / page).read_text(encoding="utf-8"))
    assert found == []


@pytest.mark.parametrize("template", sorted(p.name for p in EMAILS.iterdir()))
def test_an_email_has_no_text_that_cannot_be_translated(template):
    assert _plain_texts((EMAILS / template).read_text(encoding="utf-8")) == []


def test_a_text_that_cannot_be_translated_is_found():
    page = """<p title="A hint">Some text {{ _("fine") }} {% trans %}Fine{% endtrans %}</p>
        {{ "Yes please" if x else _("fine") }} {{ help.hint("Word", _("fine")) }}
        <script>const no = "Not a text";</script><p class="{{ 'a b' }}">{{ name }}</p>"""
    assert _plain_texts(page.replace("{{ 'a b' }}", "a b")) == [
        "A hint", "Some text", "Yes please", "Word"]


_CALL = re.compile(r"""\b(?:_|ngettext)\((?:\s*(?:"(?:[^"\\]|\\.)*")\s*,?)+""")


@pytest.mark.parametrize("script", sorted(p.name for p in (WEB / "static" / "js").glob("*.js")))
def test_a_script_has_no_text_that_cannot_be_translated(script):
    source = (WEB / "static" / "js" / script).read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/|(?<!:)//[^\n]*", "", source, flags=re.S)
    source = _CALL.sub("(", source)
    source = re.sub(r"console\.warn\(.*", "", source)     # not on the page
    found = [t for t in re.findall(r'"(?:[^"\\\n]|\\.)*"|`[^`]*`', source)
             if re.search(r"[A-Z][a-z]+ [a-z]|[a-z]{2,} [a-z]{2,} [a-z]{2,}", t)
             and not re.search(r"\bbtn\b|text-|\[title", t)]
    assert found == []


def _plain_messages(path: Path) -> list[str]:
    """The texts a route shows or answers with that do not go through ``_()``."""
    found = []
    for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(call, ast.Call) and getattr(call.func, "id", "") in ("flash", "Response") \
                and call.args and isinstance(call.args[0], (ast.Constant, ast.JoinedStr)):
            found.append(ast.unparse(call.args[0]))
    return found


@pytest.mark.parametrize("path", [WEB / "auth.py", *sorted((WEB / "routes").glob("*.py"))],
                         ids=lambda p: p.name)
def test_a_message_can_be_translated(path):
    assert _plain_messages(path) == []


# --- which language ---------------------------------------------------------------


def _language(response) -> str:
    return re.search(r'<html lang="([^"]+)"', response.get_data(as_text=True))[1]


@pytest.mark.parametrize("asked, language", [
    (None, "en"), ("nl", "nl"), ("nl-NL,nl;q=0.9,en;q=0.8", "nl"), ("nl-BE", "nl"),
    ("en-GB,nl;q=0.5", "en"), ("fr", "en"), ("fr,nl;q=0.5", "nl"), ("nonsense;;", "en"),
])
def test_the_language_of_the_browser(client, asked, language):
    headers = {"Accept-Language": asked} if asked else {}
    assert _language(client.get("/snapshots/", headers=headers)) == language


def test_the_choice_is_kept_and_goes_before_the_browser(client):
    dutch = {"Accept-Language": "nl"}
    response = client.post("/language", data={"language": "en", "next": "/snapshots/?"})
    assert response.location == "/snapshots/"
    cookie = client.get_cookie("language")
    assert cookie.value == "en" and cookie.max_age >= 300 * 24 * 3600
    assert _language(client.get("/snapshots/", headers=dutch)) == "en"
    client.post("/language", data={"language": "nl"})
    page = client.get("/snapshots/").get_data(as_text=True)
    assert 'value="nl" lang="nl"' in page and "Nederlands" in page and ">English<" in page


def test_a_language_there_is_not_changes_nothing(client):
    client.post("/language", data={"language": "../../etc"})
    assert client.get_cookie("language") is None
    client.set_cookie("language", "xx")
    assert _language(client.get("/snapshots/")) == "en"


def test_the_login_page_has_the_choice(app, client):
    app.config["APP_ENV"] = "production"
    assert client.post("/language", data={"language": "nl", "next": "/login?r=abc"}
                       ).location == "/login?r=abc"
    page = client.get("/login").get_data(as_text=True)
    assert "Gebruikersnaam" in page and "Username" not in page
    page = client.post("/login", data={"username": "x", "password": "y"}).get_data(as_text=True)
    assert "De gebruikersnaam of het wachtwoord klopt niet." in page
    # Logging in starts a new session; the language stays
    client.post("/login", data={"username": app.config["ADMIN_USER"],
                                "password": app.config["ADMIN_PASSWORD"]})
    assert _language(client.get("/snapshots/")) == "nl"


@pytest.mark.parametrize("path, back", [
    ("/snapshots/docs/?q=a+b", "/snapshots/docs/?q=a+b"),
    ("/snapshots/?_scheme=javascript&_external=1", "/snapshots/?_scheme=javascript&_external=1"),
    ("https://evil.example/", "/"), ("//evil.example/", "/"), ("/\\evil.example", "/"),
    ("/no/such/page", "/"), ("/logout", "/"), (None, "/"),
])
def test_back_to_a_page_of_this_app_only(client, path, back):
    data = {"language": "nl", **({"next": path} if path else {})}
    assert client.post("/language", data=data).location == back


# --- what a page says -------------------------------------------------------------


def test_a_text_without_a_translation_shows_in_english(dutch):
    assert i18n._("Never translated, %(name)s", name="this") == "Never translated, this"
    assert render_template_string("{% trans %}Never translated{% endtrans %}") == "Never translated"


def test_a_value_in_a_text_is_no_markup(dutch):
    assert render_template_string("{{ _('Restore %(name)s', name='<b>') }}") \
        == "&lt;b&gt; terugzetten"


def test_outside_a_page_everything_is_english(app):
    with app.app_context():
        assert i18n._("Daily") == "Daily" and i18n.language() == "en"
    assert i18n._("Daily") == "Daily" and format_bytes(1234) == "1.2 kB"


def test_dates_sizes_and_numbers(app):
    moment = datetime.fromisoformat("2027-03-14T21:40:05+00:00")
    with app.test_request_context():
        assert show(moment) == "2027-03-14 21:40 UTC"
        assert show(moment, seconds=True) == "2027-03-14 21:40:05 UTC"
        assert show(moment, weekday=True) == "Sun 2027-03-14 21:40 UTC"
        assert show_time(moment) == "21:40:05 UTC"
        assert (i18n.day("2027-03-14"), i18n.number(1234567)) == ("2027-03-14", "1,234,567")
        assert (format_bytes(1234), format_bytes(None)) == ("1.2 kB", "—")
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        assert show(moment) == "14 mrt 2027 21:40 UTC"
        assert show(moment, seconds=True) == "14 mrt 2027 21:40:05 UTC"
        assert show(moment, weekday=True) == "zo 14 mrt 2027 21:40 UTC"
        assert i18n.weekday(0) == "maandag"
        assert (i18n.day("2027-03-14"), i18n.number(1234567)) == ("14 mrt 2027", "1.234.567")
        assert (format_bytes(1234), format_bytes(52_000_000)) == ("1,2 kB", "52 MB")


def test_a_link_to_the_documentation_says_it_is_in_english(client):
    page = client.get("/snapshots/", headers={"Accept-Language": "nl"}).get_data(as_text=True)
    assert 'title="Documentatie over deze pagina (in het Engels)"' in page
    assert "(in English)" not in client.get("/snapshots/").get_data(as_text=True)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_texts_of_the_scripts(app):
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        texts = i18n.script_texts()
    assert "Daily" not in texts["texts"], "only what the scripts use"
    script = (WEB / "static" / "js" / "i18n.js").read_text(encoding="utf-8")
    run = """const window = {}; const document = {
        documentElement: {lang: LANG}, getElementById: () => ({textContent: TEXTS})};
        """ + script + """
        const {_, ngettext, num} = window;
        console.log(JSON.stringify([_("Searching…"), _("No such text"), _("%(first)s to %(last)s",
          {first: "$&", last: 2}), num(12345),
          ...[0, 1, 2, 201].map(n => ngettext("%(num)s snapshot", "%(num)s snapshots", n))]));"""

    def say(lang, texts):
        code = run.replace("LANG", json.dumps(lang)).replace("TEXTS", json.dumps(json.dumps(texts)))
        return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True,
                                         check=True).stdout)

    assert say("nl", texts) == ["Zoeken…", "No such text", "$& tot en met 2", "12.345",
                                "0 snapshots", "1 snapshot", "2 snapshots", "201 snapshots"]
    assert say("en", {}) == ["Searching…", "No such text", "$& to 2", "12,345",
                             "0 snapshots", "1 snapshot", "2 snapshots", "201 snapshots"]
