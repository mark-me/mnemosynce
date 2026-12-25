"""A configuration that cannot be used, or a task in it without a name, is told at once."""
import json
from email import message_from_string

import pytest
import yaml

from backup_server import config_problem
from backup_server import main as engine
from backup_server.config_problem import NOT_ALL_RUN, NOTHING_RUNS, STATE_FILE, read_and_tell
from config.config import TestConfig
from web import scheduler

GOOD = {"dir_backup_local": "/backups", "dir_backup_remote": "/remote",
        "tasks": [{"name": "docs", "dir_source": "/data"}]}
MAIL = {"email_sender": "a@example.com", "email_report": "b@example.com",
        "email_admin": "c@example.com"}


class _Told:
    """Reads a configuration in *folder*, and keeps what was sent."""

    def __init__(self, folder, monkeypatch):
        self.folder, self.file = folder, folder / "backup_config.yml"
        self.notes, self.mails = [], []
        self.arrives = True
        monkeypatch.setattr(config_problem, "notify", self._notify)
        monkeypatch.setattr(config_problem, "mail_server", lambda _settings, _sender: self)

    def _notify(self, _settings, note):
        self.notes.append(note)
        return self.arrives

    def send(self, _sender, recipients, message):
        if not self.arrives:
            raise OSError("no connection")
        self.mails.append((recipients, message_from_string(message)))

    def read(self, config):
        self.file.write_text(config if isinstance(config, str) else yaml.dump(config))
        return read_and_tell(str(self.file), {}, self.folder)

    def refuse(self, config):
        with pytest.raises(Exception):  # noqa: B017 - which one is ConfigFile's
            self.read(config)


@pytest.fixture
def told(tmp_path, monkeypatch):
    return _Told(tmp_path, monkeypatch)


@pytest.mark.parametrize("config, line", [
    ("tasks: [\npassword: 'secret", "The file is not valid YAML: see line 2, column 18."),
    ("", "The configuration must be made of settings, each written as name: value."),
    ("- secret", "The configuration must be made of settings, each written as name: value."),
    ({**GOOD, "tasks": "secret"},
     "'tasks' must be a list, in which each task starts with a dash (-)."),
    ({**GOOD, "sync_bandwidth_limit": "x"}, "sync_bandwidth_limit"),
    ({"tasks": []}, "Missing entries ['dir_backup_local', 'dir_backup_remote']"),
])
def test_what_is_told_of_a_configuration_that_cannot_be_used(told, config, line):
    told.refuse(config)
    (note,) = told.notes
    assert (note.event, note.title, note.problem) == ("configuration", NOTHING_RUNS, True)
    assert len(note.lines) == 1 and line in note.lines[0]
    assert "secret" not in note.lines[0]


def test_a_file_that_is_gone_or_is_not_text(told):
    with pytest.raises(FileNotFoundError):
        read_and_tell(str(told.file), {}, told.folder)
    assert "does not exist" in told.notes[0].lines[0]
    told.file.write_bytes(b"\xff\xfe\xff")
    with pytest.raises(UnicodeDecodeError):
        read_and_tell(str(told.file), {}, told.folder)
    assert told.notes[1].lines == ("The file is not text in UTF-8.",)


def test_a_task_without_a_name_is_told_and_the_others_stay(told):
    config = told.read({**GOOD, "tasks": [
        *GOOD["tasks"], {"dir_source": "/x"}, {"name": None}, {"name": ""}, "photos"]})
    assert [task["name"] for task in config.backup_config["tasks"]] == ["docs"]
    (note,) = told.notes
    assert note.title == NOT_ALL_RUN
    assert note.lines == tuple(
        f"Task {number} in the list has no name, so it does not run." for number in (2, 3, 4, 5))


def test_no_tasks_is_no_mistake(told):
    assert told.read({**GOOD, "tasks": None}).backup_config["tasks"] == []
    assert told.notes == []


def test_the_email_goes_to_who_gets_the_reports(told):
    told.refuse({**GOOD, **MAIL, "tasks": 5})
    ((recipients, mail),) = told.mails
    assert recipients == ["b@example.com", "c@example.com"]
    assert mail["Subject"] == NOTHING_RUNS
    assert "- 'tasks' must be a list" in mail.get_payload(decode=True).decode()


def test_it_is_told_once_a_day_and_again_when_it_changes(told, monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(config_problem.time, "time", lambda: now)
    told.refuse("tasks: [")
    told.refuse("tasks: [")
    assert len(told.notes) == 1
    told.refuse("- a list")
    assert len(told.notes) == 2
    now += 24 * 3600
    told.refuse("- a list")
    assert len(told.notes) == 3
    told.read(GOOD)
    assert not (told.folder / STATE_FILE).exists()
    told.refuse("- a list")
    assert len(told.notes) == 4


def test_it_is_tried_again_when_nothing_arrived(told):
    told.arrives = False
    for _ in range(2):
        told.refuse({**GOOD, **MAIL, "tasks": 5})
    assert len(told.notes) == 2 and "could not be sent" in told.notes[0].lines[0]
    assert not (told.folder / STATE_FILE).exists()


def test_an_error_while_telling_hides_nothing(told, monkeypatch):
    def crash(*_args):
        raise RuntimeError("a bug")

    monkeypatch.setattr(config_problem, "notify", crash)
    with pytest.raises(yaml.YAMLError):
        told.read("tasks: [")
    assert told.read({**GOOD, "tasks": [*GOOD["tasks"], {}]}).problems


def test_a_run_tells(told, monkeypatch):
    cfg = TestConfig()
    cfg.DB_PATH = told.folder / "log.db"
    monkeypatch.setattr(engine, "get_config", lambda: cfg)
    monkeypatch.chdir(told.folder)
    told.file.write_text("tasks: [")
    with pytest.raises(yaml.YAMLError):
        engine.main(str(told.file), mail_settings={}, task_name="docs")
    assert [note.title for note in told.notes] == [NOTHING_RUNS]


@pytest.mark.parametrize("complete", [True, False])
def test_the_start_of_the_app_tells_once_the_setup_is_done(told, app, monkeypatch, complete):
    monkeypatch.setitem(app.config, "CONFIG_PATH", told.file)
    monkeypatch.setitem(app.config, "DB_PATH", told.folder / "log.db")
    # Next to the configuration, as the app wrote it when the setup was finished
    (told.folder / "setup_state.json").write_text(json.dumps({"complete": complete}))
    told.file.unlink(missing_ok=True)
    scheduler.tell_config_problem(app)  # no file yet: nothing to tell
    told.file.write_text("tasks: [")
    scheduler.tell_config_problem(app)
    assert [note.title for note in told.notes] == [NOTHING_RUNS] * complete
