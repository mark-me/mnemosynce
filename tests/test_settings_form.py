"""The form for the general settings, without its page (#253)."""

import pytest
import yaml

from web.config_file import problem_text
from web.config_save import config_errors
from web.settings_form import FIELDS, apply, form_values, settings_values

CONFIG = """\
# My backups

dir_backup_local: /backups   # the big disk
dir_backup_remote: "backup@nas:/volume1/backups"

# --- Email ---
email_sender: 'me@example.com'
email_report: me@example.com  # that is me
my_own_field: [1,   2]
store_warning_days: 7

# --- When ---
schedule: {cron: "0 4 * * *", enabled: true}

# --- Tasks ---
tasks:
    -   name: photos      # first
        dir_source: /data/photos
"""


def _apply(text: str = CONFIG, **changed) -> str:
    """The file after the form is saved with some fields changed."""
    config = yaml.safe_load(text)
    return apply(text, settings_values({**form_values(config), **changed}, config))


def test_a_form_saved_as_it_was_changes_nothing():
    assert _apply() == CONFIG


def test_a_changed_setting_leaves_the_rest_as_it_was():
    assert _apply(local_path="/mnt/new") == CONFIG.replace(": /backups ", ": /mnt/new ")
    assert _apply(email_report="you@example.com") == CONFIG.replace(
        "report: me@example.com", "report: you@example.com")
    assert _apply(store_warning_days="30") == CONFIG.replace("days: 7", "days: 30")


def test_an_empty_setting_is_taken_out_and_the_comments_around_it_stay():
    assert _apply(store_warning_days="") == CONFIG.replace("store_warning_days: 7\n", "")
    text = _apply(email="")
    assert text == CONFIG.replace("email_sender: 'me@example.com'\n", "").replace(
        "email_report: me@example.com  # that is me\n", "")
    assert form_values(yaml.safe_load(text))["email"] == ""


def test_a_new_setting_goes_next_to_the_others():
    text = _apply(email_admin="admin@example.com", sync_bandwidth_limit="5M", monthly_check="")
    assert text == CONFIG.replace(
        "# that is me\n", "# that is me\nemail_admin: admin@example.com\n").replace(
        "store_warning_days: 7\n",
        "store_warning_days: 7\nsync_bandwidth_limit: 5M\nmonthly_check: false\n")


def test_every_setting_is_read_and_written():
    config = {"dir_backup_local": "/b", "dir_backup_remote": "u@h:/r", "email_sender": "a@b",
              "email_report": "c@d", "email_admin": "e@f", "language": "nl",
              "store_warning_days": 3, "sync_bandwidth_limit": 0,
              "retention": {"daily": 14, "yearly": 0}, "monthly_check": False,
              "email_when": "weekly", "email_summary_day": "friday", "email_summary_time": "18:30"}
    assert tuple(config) == FIELDS
    assert settings_values(form_values(config), config) == config
    assert yaml.safe_load(apply("", config)) == config
    assert yaml.safe_load(apply("# nothing yet", config)) == config


def test_the_monthly_check_is_on_by_default():
    assert form_values({})["monthly_check"] == "on"
    assert "monthly_check" not in _apply()
    off = _apply(monthly_check="")
    assert yaml.safe_load(off)["monthly_check"] is False
    assert yaml.safe_load(_apply(off, monthly_check="on"))["monthly_check"] is True


def test_a_form_without_the_stores_leaves_them_as_they_are():
    form = {k: v for k, v in form_values(yaml.safe_load(CONFIG)).items()
            if not k.startswith(("local_", "remote_"))}
    assert apply(CONFIG, settings_values(form)) == CONFIG


@pytest.mark.parametrize("field, value, message", [
    ("local_path", "", "dir_backup_local"),
    ("store_warning_days", "abc", "store_warning_days"),
    ("sync_bandwidth_limit", "fast", "not 'fast'"),
    ("sync_bandwidth_limit", "no", "not 'no'"),   # YAML reads no without quotes as false
    ("email_report", "", "email_report"),
])
def test_a_wrong_value_is_refused_by_the_editors_checks(app, field, value, message):
    with app.test_request_context():
        assert config_errors(CONFIG) == []
        errors = config_errors(_apply(**{field: value}))
    assert len(errors) == 1 and message in errors[0]


def test_a_file_that_is_not_valid_yaml_is_refused_with_the_line(app):
    with pytest.raises(yaml.YAMLError) as refused:
        apply("dir_backup_local: /b\ntasks:\n  - name: [a\nx: 1\n", {"store_warning_days": 3})
    assert refused.value.problem_mark.line + 1 == 4
    with app.test_request_context():
        assert "line 4" in problem_text(refused.value)


def test_a_file_without_settings_is_refused():
    with pytest.raises(ValueError):
        apply("- a\n", {"dir_backup_local": "/new"})


@pytest.mark.parametrize("text", [
    "{dir_backup_local: /b, tasks: []}   # short\n",      # between braces
    "dir_backup_local: &x /b\nother: *x   # the same\n",  # another setting refers to the value
])
def test_a_file_that_cannot_be_changed_line_by_line_is_still_written(text):
    written = apply(text, {"dir_backup_local": "/new"})
    assert yaml.safe_load(written) == {**yaml.safe_load(text), "dir_backup_local": "/new"}
    assert text[text.index("#"):] in written


def test_what_cannot_be_written_is_refused():
    with pytest.raises(ValueError):
        apply("{email_admin: a@b, email_admin: c@d}\n", {"email_admin": "e@f"})


@pytest.mark.parametrize("text, values, expected", [
    ("email_admin:   # nobody\ntasks: []\n", {"email_admin": "a@b"},
     "email_admin: a@b   # nobody\ntasks: []\n"),
    ("email_admin:\n", {"email_admin": None}, ""),
    ("tasks: []", {"store_warning_days": 3}, "store_warning_days: 3\ntasks: []"),
    ("dir_backup_local: /b", {"store_warning_days": 3},
     "dir_backup_local: /b\nstore_warning_days: 3\n"),
    ("store_warning_days: 1\nstore_warning_days: 2\n", {"store_warning_days": None}, ""),
    ("store_warning_days: 1\nstore_warning_days: 2\n", {"store_warning_days": 1},
     "store_warning_days: 1\nstore_warning_days: 1\n"),
    ("dir_backup_local: >\n  /b\n\n# next\ntasks: []\n", {"dir_backup_local": "/c"},
     "dir_backup_local: /c\n\n# next\ntasks: []\n"),
    ("email_admin:\n  - a\n\n# next\ntasks: []\n", {"email_admin": None},
     "\n# next\ntasks: []\n"),
    ("monthly_check: yes\n", {"monthly_check": True}, "monthly_check: yes\n"),
    ("monthly_check: 1\n", {"monthly_check": True}, "monthly_check: true\n"),
    ("dir_backup_local: /b\r\nx: 1\r\n", {"dir_backup_local": "/é: #1"},
     "dir_backup_local: '/é: #1'\r\nx: 1\r\n"),
])
def test_the_ways_a_setting_can_be_written(text, values, expected):
    assert apply(text, values) == expected
