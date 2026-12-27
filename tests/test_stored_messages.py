"""What the engine says in English is shown in the language of the page. That every message
the engine makes is known, the fixture ``_messages_can_be_translated`` checks in all tests."""
import pytest

from backup_server import check, database, messages, retention, space, stop
from backup_server.check import REMOTE, SOURCE, Check
from backup_server.database import LogDB
from backup_server.dumps import dump_errors
from backup_server.language import speaking
from backup_server.messages import recognized
from backup_server.space import parse_remote
from web.messages import stored
from web.run_state import state


@pytest.fixture
def dutch(app):
    with app.test_request_context(headers={"Accept-Language": "nl"}):
        yield


@pytest.mark.parametrize("message", [
    stop.STOPPED_STEP, stop.NOT_RUN_STEP, stop.STOPPED_SPACE, database.INTERRUPTED_STEP,
    database.NOT_REACHED_STEP, database.INTERRUPTED_RESTORE, database.INTERRUPTED_CHECK,
])
def test_the_reasons_that_are_constants(dutch, message):
    assert recognized(message) == (message, {})
    assert stored(message) != message


def test_what_the_remote_store_could_not_count(dutch):
    lines = [f"error {figure} no such file" for figure in space._FIGURES]
    for error in parse_remote("\n".join([*lines, "error used", "used x"]), 0)["errors"]:
        assert recognized(error), error
    for figure in space._FIGURES.values():
        with speaking("nl"):
            assert messages._figure(figure) != figure


def _done(against: str, kinds: list[str], tmp_path) -> str:
    """How a check ends that found a difference of each of *kinds*."""
    one = Check(task="docs", snapshot="2027-03-14", against=against, task_dir=tmp_path,
                dir_source="/source", dir_remote="/remote")
    one.status = {**one._new_status(0), "files": 12345, "bytes": 1_234_567_890}
    one._sort([{"path": str(i), "kind": kind} for i, kind in enumerate(kinds)])
    return one._done_text()


@pytest.mark.parametrize("against, kinds, shown", [
    (REMOTE, [], "Gelijk aan de externe opslag: 12.345 bestanden, 1,2 GB aan beide kanten gelezen"),
    (REMOTE, ["missing"], "Vergeleken met de externe opslag: 1 verschil: 1 ontbrekend; "
                          "12.345 bestanden, 1,2 GB gelezen"),
    (REMOTE, ["missing", "extra", "different", "extra"],
     "Vergeleken met de externe opslag: 4 verschillen: 1 ontbrekend, 2 extra, 1 anders; "
     "12.345 bestanden, 1,2 GB gelezen"),
    (SOURCE, [], "Gelijk aan de bron: 12.345 bestanden, 1,2 GB aan beide kanten gelezen"),
    (SOURCE, ["changed", "added", "removed"],
     "Vergeleken met de bron: geen beschadigd bestand; 3 gewijzigd, toegevoegd of verwijderd "
     "sinds de backup; 12.345 bestanden, 1,2 GB gelezen"),
    (SOURCE, ["damaged", "damaged"], "Vergeleken met de bron: 2 beschadigde bestanden; "
                                     "12.345 bestanden, 1,2 GB gelezen"),
])
def test_how_a_check_ended(dutch, tmp_path, against, kinds, shown):
    assert stored(_done(against, kinds, tmp_path)) == shown


def test_every_kind_of_difference_has_its_word(dutch):
    kinds = [check.MISSING, check.EXTRA, check.DIFFERENT, check.DAMAGED, check.CHANGED,
             check.ADDED, check.REMOVED]
    total = check.MAX_LISTED + 1
    found = f"{total} differences: " + ", ".join(f"1 {k}" for k in kinds)
    message = (f"The check was stopped after 1 file; {found} (the first {check.MAX_LISTED} "
               "listed).")
    assert stored(message) == (
        "De controle is gestopt na 1 bestand; 1.001 verschillen: 1 ontbrekend, 1 extra, 1 anders, "
        "1 beschadigd, 1 gewijzigd, 1 toegevoegd, 1 verwijderd (de eerste 1.000 staan in de "
        "lijst).")


@pytest.mark.parametrize("message, shown", [
    ("Restored 3 files to /a; b/c on this machine",
     "3 bestanden teruggezet naar /a; b/c op deze machine"),
    ("Restored 3 files to /a on nas; 1 of them was the same already; the current version is now "
     "/a.before",
     "3 bestanden teruggezet naar /a op nas; 1 daarvan was al gelijk; de vorige versie heet nu "
     "/a.before"),
    ("Restored 1 file to /a on nas; it was the same already",
     "1 bestand teruggezet naar /a op nas; het was al gelijk"),
    ("rsync stopped with exit code 23 after 1 file, at /a/b: Permission denied (13). What it "
     "wrote stays.",
     "rsync stopte met code 23 na 1 bestand, bij /a/b: Permission denied (13). Wat al is "
     "geschreven, blijft staan."),
    ("rsync stopped with exit code 12 after 2 files: no reason given. No difference found so far.",
     "rsync stopte met code 12 na 2 bestanden: geen reden gegeven. Tot dan toe geen verschil "
     "gevonden."),
    ("Cannot reach host 'nas': no answer to ping and no SSH connection as 'jan': timed out",
     "Kan 'nas' niet bereiken: geen antwoord op een ping en geen SSH-verbinding als 'jan': "
     "timed out"),
])
def test_a_message_with_what_differs_each_time(dutch, message, shown):
    assert stored(message) == shown


@pytest.mark.parametrize("kind, name, shown", [
    ("restore", "Restore of a/b (c).txt (2027-03-14) to docs",
     "a/b (c).txt (2027-03-14) terugzetten in docs"),
    ("check", "Check of 2027-03-14 of docs against the remote store",
     "Controle van 2027-03-14 van docs met de externe opslag"),
    ("check", "Check of 2027-03-14 of docs against the source",
     "Controle van 2027-03-14 van docs met de bron"),
    ("check", "Monthly check of 2 tasks against the remote store",
     "Maandelijkse controle van 2 taken met de externe opslag"),
    ("backup", "all tasks", "alle taken"),
    ("backup", "docs, photos", "docs, photos"),
])
def test_the_name_of_a_run(client, kind, name, shown):
    state.start(name, kind=kind)
    try:
        dutch = {"Accept-Language": "nl"}
        assert client.get("/progress/state", headers=dutch).get_json()["task_name"] == shown
        assert client.get("/progress/state").get_json()["task_name"] == name
        for page in ("/activity/", "/dashboard/"):
            text = client.get(page, headers=dutch).get_data(as_text=True)
            assert shown in text and (shown == name or name not in text)
    finally:
        state.finish(success=True)


def test_what_is_not_known_stays_as_it_is(dutch):
    assert stored("Something of an older version: 100% <b>") == \
        "Something of an older version: 100% <b>"
    assert stored(None) == ""


def test_an_english_page_shows_it_as_it_is(app):
    with app.test_request_context():
        assert stored(stop.STOPPED_STEP) == stop.STOPPED_STEP


def test_the_pages_show_it(app, client):
    with LogDB(str(app.config["DB_PATH"])) as db:
        db.end_restore(db.start_restore("docs", 0, "2027-03-14", "a.txt", "/s/a.txt", "replace"),
                       {"dt_end": 1, "success": True, "files": 1, "bytes": 1,
                        "message": "Restored 1 file to /s/a.txt on this machine"})
    dutch = client.get("/activity/", headers={"Accept-Language": "nl"})
    assert "1 bestand teruggezet naar /s/a.txt op deze machine" in dutch.get_data(as_text=True)
    page = client.get("/activity/").get_data(as_text=True)
    assert "Restored 1 file to /s/a.txt on this machine" in page


@pytest.mark.parametrize("message, shown", [
    ("relay.lan:25 (not encrypted, no login)",
     "relay.lan:25 (niet versleuteld, zonder aanmelding)"),
    ("smtp.gmail.com:465 (SSL)", "smtp.gmail.com:465 (SSL)"),
    ("Cannot read SMTP_PASSWORD_FILE (/run/a: b): there is no such file.",
     "Kan SMTP_PASSWORD_FILE (/run/a: b) niet lezen: dat bestand is er niet."),
    ("SMTP_LOGIN is 'none', but SMTP_USER and SMTP_PASSWORD are set: remove one or the other.",
     "SMTP_LOGIN is 'none', maar SMTP_USER en SMTP_PASSWORD zijn ook ingesteld: haal het een of "
     "het ander weg."),
    ("The server did not answer within 10 seconds.",
     "De server antwoordde niet binnen 10 seconden."),
])
def test_what_is_wrong_with_a_setting(dutch, message, shown):
    assert stored(message) == shown


def test_every_problem_with_the_dump_settings(dutch):
    """Each says which task and setting it is about, in Dutch, also where one text is the
    beginning of another."""
    def errors(**task):
        return [stored(e) for e in dump_errors({"name": "a", "dir_source": "/s", **task})]

    assert errors(before_backup={"mysql": {}}) == [
        "Taak 'a': before_backup: mysql heeft 'container' nodig voor een database in Docker, of "
        "'database' voor een op de machine zelf, niet allebei."]
    assert errors(before_backup={"postgres": {"port": 1}}) == [
        "Taak 'a': before_backup: postgres heeft geen instelling 'port'; wel database, user, "
        "container, to.",
        "Taak 'a': before_backup: postgres heeft 'database' nodig."]


DUTCH = {"Accept-Language": "nl"}


def test_the_pages_say_what_is_wrong_with_a_setting(app, client, monkeypatch):
    monkeypatch.setattr("web.routes.general.is_setup_complete", lambda app: True)
    app.config.update(NOTIFY_SERVICE="ntfy", NOTIFY_URL="")
    wrong = "NOTIFY_SERVICE is ingesteld zonder NOTIFY_URL of NOTIFY_URL_FILE."
    for page in ("/dashboard/", "/general/"):
        assert wrong in client.get(page, headers=DUTCH).get_data(as_text=True)
    answer = client.post("/connections/notification", json={}, headers=DUTCH)
    assert answer.get_json()["error"] == wrong
    assert client.post("/connections/notification", json={}).get_json()["error"] == \
        "NOTIFY_SERVICE is set without NOTIFY_URL or NOTIFY_URL_FILE."


def test_the_editor_says_what_is_wrong(client):
    raw = "dir_backup_local: /l\ndir_backup_remote: /r\nmonthly_check: <b>\nemail_when: x\n" \
          "schedule: {cron: 0 99 * * *, enabled: true}\ntasks:\n  - name: a\n"
    page = client.post("/config/", data={"raw_yaml": raw}, headers=DUTCH).get_data(as_text=True)
    for said in ("monthly_check moet true of false zijn", "email_when moet een van deze zijn",
                 "Het algemene schema: de cron-expressie", "ontbreekt de instelling"):
        assert page.count(said) == 2, said      # above the page, and in it
    # What comes from the configuration is no markup, also in a message above the page
    assert "niet &#39;&lt;b&gt;&#39;" in page and "'<b>'" not in page


def test_why_the_retention_removed_nothing(dutch):
    shown = stored(retention.doubtful_dates(["2026-12-24", "2035-01-01"]))
    assert "tussen die van 2026-12-24 en 2035-01-01 zit meer dan een jaar" in shown
