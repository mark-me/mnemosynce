"""The language of what is sent: ``language`` in the configuration, for every notification."""
import ast
import json
import logging
import re
import threading
from datetime import datetime
from pathlib import Path

import pytest
import yaml

import backup_server.main as main_module
from backup_server import check_report, language, notify, run_warning, stale_warning, store_warning
from backup_server.config_file import ConfigFile, language_errors
from backup_server.config_problem import NOTHING_RUNS, STATE_FILE, read_and_tell
from backup_server.database import LOCAL, REMOTE, LogDB
from backup_server.language import of_config, speaking
from backup_server.notify import Notification, Notifier
from tests.helpers import make_step, make_task_status
from web import store as store_module
from web.config_save import config_errors
from web.monthly_check import tell_checks
from web.stale import check_stale, late_tasks
from web.store import check_one

NOW = datetime(2027, 3, 14, 21, 40).timestamp()
DAY = 86400.0
ENGINE = Path(language.__file__).parent


@pytest.fixture
def sent(monkeypatch):
    """The notifications that were sent."""
    notes = []

    def send(self, note):
        notes.append((note, json.loads(self._request(note).data)))

    monkeypatch.setattr(Notifier, "send", send)
    return notes


HOOK = {"NOTIFY_SERVICE": "webhook", "NOTIFY_URL": "http://127.0.0.1/hook"}


@pytest.fixture
def app_in(app):
    """The web app with a webhook and *language* in its configuration."""
    app.config.update(HOOK)

    def write(code):
        config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
        for key in ("email_sender", "email_report", "email_admin", "language"):
            config.pop(key, None)
        config["tasks"] = [{"name": "docs", "dir_source": "/s", "stale_after_days": 2}]
        app.config["CONFIG_PATH"].write_text(
            yaml.dump({**config, **({"language": code} if code else {})}))
        return app
    return write


# --- which language -----------------------------------------------------------------


@pytest.mark.parametrize("config, code", [
    ({}, "en"), ({"language": None}, "en"), ({"language": "en"}, "en"), ({"language": "nl"}, "nl"),
    (None, "en"), ("nl", "en"),
])
def test_the_language_of_a_configuration(config, code, caplog):
    assert of_config(config) == code
    assert caplog.records == []


@pytest.mark.parametrize("wrong", ["xx", "../nl", "NL", False, 5, ["nl"], {"nl": 1}])
def test_one_that_does_not_exist_is_refused_and_sends_in_english(wrong, minimal_config, caplog):
    text = yaml.dump({**yaml.safe_load(minimal_config.read_text()), "language": wrong})
    (error,) = [e for e in config_errors(text) if "language" in e]
    assert error.startswith("language must be one of en, nl, not ")
    # A run goes on: the configuration can be from before the language was gone
    minimal_config.write_text(text)
    config = ConfigFile(str(minimal_config)).read()
    assert of_config(config) == "en"
    assert "what is sent is in English" in caplog.text


@pytest.mark.parametrize("config", [{}, {"language": "nl"}, {"language": "en"}])
def test_one_that_exists_is_no_mistake(config):
    assert language_errors(config) == []


def test_the_language_is_of_one_thread_and_ends_with_its_block():
    seen = []
    with speaking("nl"):
        other = threading.Thread(target=lambda: seen.append(language.language()))
        other.start()
        other.join()
        with pytest.raises(ValueError), speaking("en"):
            raise ValueError
        assert language.language() == "nl"
    assert seen == ["en"] and language.language() == "en"


def test_a_text_without_a_translation_is_english():
    with speaking("nl"):
        assert language._("Never translated, %(text)s", text="this") == "Never translated, this"
    with speaking("xx"):
        assert language._("the source") == "the source"


def test_the_engine_uses_nothing_of_the_web_ui():
    for path in ENGINE.rglob("*.py"):
        used = [node for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                if isinstance(node, (ast.Import, ast.ImportFrom))]
        names = [n for node in used for n in (
            [node.module or ""] if isinstance(node, ast.ImportFrom)
            else [a.name for a in node.names])]
        assert not [n for n in names if re.match(r"(web|flask)", n)], path.name


# --- every notification, word for word ------------------------------------------------

FAILED = [make_task_status("docs", False, [make_step("backup", True), make_step("sync", False)]),
          make_task_status("foto’s", False, [])]
INTERRUPTED = {"kind": "interrupted", "task": "docs", "dt": NOW, "detail": "sync"}
MISSED = {"kind": "missed", "task": "docs", "dt": NOW, "detail": "down"}
CHECK = {"task": "docs", "snapshot": "2027-03-14", "against": "remote", "dt_start": NOW,
         "success": False, "faults": 2, "completed": True,
         "message": "Against the source: 2 damaged files; 1,234 files, 1.2 GB read"}
LATE = {"task": "docs", "days": 3, "limit": 2, "copy_only": False}
FULL = {"days_left": 5, "free": 5_200_000_000, "size": 1_000_000_000_000, "pace": 1.1e9}

NOTES = {
    "a run that failed": (
        lambda: run_warning.failed_run(FAILED, []),
        ("Backup failed: 2 tasks",
         "docs: the sync step failed\nfoto’s: the backup failed"),
        ("Backup mislukt: 2 taken",
         "docs: de stap versturen is mislukt\nfoto’s: de backup is mislukt")),
    "a run that failed, without its email": (
        lambda: run_warning.failed_run(FAILED[1:], []).without_email(),
        ("Backup failed: foto’s",
         "The email about this could not be sent; the log says why.\nfoto’s: the backup failed"),
        ("Backup mislukt: foto’s",
         "De e-mail hierover kon niet worden verstuurd; in het log staat waarom.\n"
         "foto’s: de backup is mislukt")),
    "a run that was interrupted": (
        lambda: run_warning.failed_run([], [INTERRUPTED]),
        ("Backup did not complete: docs",
         "docs: The run that started at 2027-03-14 21:40 UTC was interrupted during the sync step"),
        ("Backup niet afgemaakt: docs",
         "docs: De backup die begon op 14 mrt 2027 21:40 UTC is onderbroken tijdens de stap "
         "versturen")),
    "runs that were missed": (
        lambda: run_warning.failed_run([], [MISSED, {**MISSED, "detail": "busy"}]),
        ("2 earlier backup runs did not complete",
         "docs: The scheduled run of 2027-03-14 21:40 UTC did not run: Mnemosynce was not running\n"
         "docs: The scheduled run of 2027-03-14 21:40 UTC did not run: the previous run of the "
         "task was still going"),
        ("2 eerdere backups zijn niet afgemaakt",
         "docs: De geplande backup van 14 mrt 2027 21:40 UTC is niet gemaakt: Mnemosynce draaide "
         "niet\n"
         "docs: De geplande backup van 14 mrt 2027 21:40 UTC is niet gemaakt: de vorige backup van "
         "de taak liep nog")),
    "a report that was not sent": (
        lambda: notify.email_failed("report"),
        ("Email not sent: back-up report",
         "The back-up report could not be emailed; the log says why.\n"
         "Nothing failed in the backup itself."),
        ("E-mail niet verstuurd: backuprapport",
         "Het backuprapport kon niet worden gemaild; in het log staat waarom.\n"
         "In de backup zelf is niets mislukt.")),
    "a summary that was not sent": (
        lambda: notify.email_failed("summary"),
        ("Email not sent: weekly summary",
         "The weekly summary could not be emailed; the log says why.\n"
         "Mnemosynce tries again every hour."),
        ("E-mail niet verstuurd: weekoverzicht",
         "Het weekoverzicht kon niet worden gemaild; in het log staat waarom.\n"
         "Mnemosynce probeert het elk uur opnieuw.")),
    "the test": (
        notify.trial_message,
        ("Mnemosynce: test notification",
         "Notifications work. You get one when something needs a look."),
        ("Mnemosynce: testmelding",
         "Meldingen werken. Je krijgt er een als iets aandacht nodig heeft.")),
    "a task that is late": (
        lambda: stale_warning.notice([LATE], []),
        ("Backups stopped: docs — no backup for 3 days", "docs: No backup for 3 days"),
        ("Backups blijven uit: docs — al 3 dagen geen backup", "docs: Al 3 dagen geen backup")
    ),
    "tasks that are late, and one that is back": (
        lambda: stale_warning.notice([LATE, {**LATE, "task": "nas", "copy_only": True}], ["pi"]),
        ("Backups stopped: 2 tasks have had no successful backup for days",
         "docs: No backup for 3 days\nnas: No copy on the remote store for 3 days\n"
         "pi: has a successful backup again"),
        ("Backups blijven uit: 2 taken hebben al dagen geen gelukte backup", None)),
    "a task that is back": (
        lambda: stale_warning.notice([], ["docs", "pi"]),
        ("Backups back: docs, pi",
         "docs: has a successful backup again\npi: has a successful backup again"),
        ("Backups lopen weer: docs, pi",
         "docs: heeft weer een gelukte backup\npi: heeft weer een gelukte backup")),
    "the local store that fills up": (
        lambda: store_warning.notice(LOCAL, FULL),
        ("Local backup store almost full: full in about 5 days",
         "5.2 GB free of 1.0 TB, and about 1.1 GB more a day."),
        ("Lokale opslag bijna vol: vol over ongeveer 5 dagen",
         "5,2 GB vrij van 1,0 TB, en er komt ongeveer 1,1 GB per dag bij.")),
    "the remote store with room again": (
        lambda: store_warning.notice(REMOTE, None),
        ("Remote backup store has room again", "Remote backup store has room again"),
        ("De externe opslag heeft weer ruimte", "De externe opslag heeft weer ruimte")),
    "a check with a fault": (
        lambda: check_report.notice([CHECK]),
        ("Snapshot check: 2 differences with the remote store in docs 2027-03-14",
         "docs 2027-03-14: Against the source: 2 damaged files; 1,234 files, 1.2 GB read"),
        ("Controle van snapshot: 2 verschillen met de externe opslag in docs 2027-03-14",
         "docs 2027-03-14: Vergeleken met de bron: 2 beschadigde bestanden; 1.234 bestanden, "
         "1,2 GB gelezen")),
    "a check that could not be done": (
        lambda: check_report.notice([{**CHECK, "faults": 0, "message": "said by rsync"}]),
        ("Snapshot check could not be done: docs 2027-03-14",
         "docs 2027-03-14: said by rsync"),
        ("Controle van snapshot niet gelukt: docs 2027-03-14", "docs 2027-03-14: said by rsync")),
    "a long one": (
        lambda: Notification("test", "t", tuple("abcdefghijklm")),
        ("t", "a\nb\nc\nd\ne\nf\ng\nh\ni\nj\n… and 3 more"),
        ("t", "a\nb\nc\nd\ne\nf\ng\nh\ni\nj\n… en nog 3")),
}


@pytest.mark.parametrize("which", NOTES)
def test_a_notification_in_each_language(which):
    make, english, dutch = NOTES[which]
    note = make()
    assert (note.title, note.message) == english
    with speaking("nl"):
        translated = make()
    # Read outside the block, as it is when it is sent
    assert translated.title == dutch[0]
    assert dutch[1] is None or translated.message == dutch[1]
    assert (translated.event, translated.problem) == (note.event, note.problem)


# --- who sends them uses the setting ----------------------------------------------------


@pytest.mark.parametrize("code, title", [
    (None, "Backup failed: docs"), ("nl", "Backup mislukt: docs"), ("xx", "Backup failed: docs")])
def test_a_run_tells_in_the_language(tmp_path, sent, caplog, code, title):
    """As ``main()`` does it, from the web UI and from the command line."""
    caplog.set_level(logging.INFO)
    with LogDB(str(tmp_path / "log.db")) as db:
        main_module._report({"email_admin": "", "language": code}, HOOK, db,
                            [make_task_status("docs", False)], tmp_path / "run.json")
    ((_, body),) = sent
    assert set(body) == {"app", "event", "problem", "title", "message", "url"}
    assert (body["event"], body["title"]) == ("run_failed", title)
    assert "mislukt" not in caplog.text
    assert ("There is no language 'xx'" in caplog.text) == (code == "xx")


@pytest.mark.parametrize("code, title", [
    (None, "No backup for 10 days"), ("nl", "al 10 dagen geen backup")])
def test_the_warnings_of_the_web_app_are_in_the_language(app_in, sent, monkeypatch, code, title):
    app = app_in(code)
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_stale_state("docs", NOW - 10 * DAY, None, None)
    assert check_stale(app, NOW)
    monkeypatch.setattr(store_module, "store", lambda *a, **k: {**FULL, "warning": True})
    assert check_one(app, LOCAL, NOW)
    assert tell_checks(app, [CHECK])
    app.test_client().post("/connections/notification", json={})
    late, store, check, test = (note for note, _ in sent)
    assert title.lower() in late.title.lower()
    words = ("Local backup store", "Snapshot check", "test notification") if code is None \
        else ("Lokale opslag", "Controle van snapshot", "testmelding")
    assert all(word in note.title for word, note in zip(words, (store, check, test), strict=True))


def test_the_dashboard_stays_in_the_language_of_the_page(app_in):
    app = app_in("nl")
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.set_stale_state("docs", NOW - 10 * DAY, None, None)
    with app.test_request_context():
        assert late_tasks(app, NOW)["docs"]["text"] == "No backup for 10 days"
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        assert late_tasks(app, NOW)["docs"]["text"] == "Al 10 dagen geen backup"


@pytest.mark.parametrize("text, title, line", [
    ("language: nl\ndir_backup_local: /a\ndir_backup_remote: /b\ntasks: 5",
     "Er kan geen backup draaien: er zit een fout in de configuratie",
     "'tasks' moet een lijst zijn"),
    ("language: nl\ntasks: []", "Er kan geen backup draaien", "ontbreken ['dir_backup_local'"),
    ("language: nl\ndir_backup_local: /a\ndir_backup_remote: /b\ntasks: []\nmonthly_check: 5\n"
     "store_warning_days: x", "Er kan geen backup draaien",
     "monthly_check moet true of false zijn"),
    ("language: nl\ndir_backup_local: /a\ndir_backup_remote: /b\ntasks: [{dir_source: /x}, "
     "{name: a, dir_source: /x}]", "Niet elke taak kan draaien",
     "Taak 1 in de lijst heeft geen naam"),
    # The language cannot be read either
    ("language: nl\ntasks: [", NOTHING_RUNS, "The file is not valid YAML: see line 2"),
])
def test_a_mistake_in_the_configuration_is_told_in_the_language_it_names(
        tmp_path, sent, caplog, monkeypatch, text, title, line):
    file = tmp_path / "backup_config.yml"
    file.write_text(text)
    for later in (0, 60):       # told once: what was told is kept in English
        monkeypatch.setattr("backup_server.config_problem.time.time", lambda at=NOW + later: at)
        try:
            read_and_tell(str(file), HOOK, tmp_path)
        except Exception as exc:
            assert not isinstance(exc, (NameError, AttributeError, TypeError))
    ((note, body),) = sent
    assert title in note.title and any(line in one for one in note.lines)
    assert body["event"] == "configuration"
    assert "configuratie" not in (tmp_path / STATE_FILE).read_text() + caplog.text


# --- the setting ----------------------------------------------------------------------


def _chosen(page: str) -> str:
    select = re.search(r'<select[^>]*name="language".*?</select>', page, re.S)[0]
    return re.search(r'<option value="(\w+)"[^>]*selected', select)[1]


def test_the_general_page_shows_and_saves_it(client, app_in, monkeypatch):
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    app = app_in(None)
    dutch = {"Accept-Language": "nl"}
    # English until it is chosen, also for who reads the web UI in Dutch
    page = client.get("/general/", headers=dutch).get_data(as_text=True)
    assert _chosen(page) == "en" and "Taal van e-mails en meldingen" in page
    config = yaml.safe_load(app.config["CONFIG_PATH"].read_text())
    app.config["CONFIG_PATH"].write_text(yaml.dump(
        {**config, "dir_backup_local": "/a", "dir_backup_remote": "/b"}))
    form = {"local_path": "/a", "remote_kind": "local", "remote_path": "/b", "monthly_check": "on"}

    def save(code):
        response = client.post("/general/save", data={**form, "language": code})
        return response, yaml.safe_load(app.config["CONFIG_PATH"].read_text()).get("language")

    assert save("en")[1] is None, "what counts without the setting is not written"
    assert save("nl")[1] == "nl"
    assert _chosen(client.get("/general/").get_data(as_text=True)) == "nl"
    response, still = save("xx")
    assert response.status_code == 422 and still == "nl"
    assert save("en")[1] == "en"


def test_a_wrong_one_in_the_file_can_be_put_right(client, app_in, monkeypatch):
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    app_in("xx")
    assert _chosen(client.get("/general/").get_data(as_text=True)) == "en"


def test_the_setup_wizard_starts_with_the_language_it_is_used_in(client, app):
    app.config["CONFIG_PATH"].unlink()
    dutch = {"Accept-Language": "nl"}
    assert _chosen(client.get("/setup/stores").get_data(as_text=True)) == "en"
    assert _chosen(client.get("/setup/stores", headers=dutch).get_data(as_text=True)) == "nl"
    client.post("/setup/stores", headers=dutch, data={
        "local_path": "/a", "remote_kind": "local", "remote_path": "/b", "language": "nl"})
    assert yaml.safe_load(app.config["CONFIG_PATH"].read_text())["language"] == "nl"
    # What is chosen stays, whoever looks
    assert _chosen(client.get("/setup/stores").get_data(as_text=True)) == "nl"
