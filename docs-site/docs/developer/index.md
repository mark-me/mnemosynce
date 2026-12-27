---
icon: lucide/code-2
---

# Developer guide

This guide is for contributors and anyone who wants to understand, extend, or deploy Mnemosynce from source. It assumes familiarity with Python, Flask, and basic shell scripting.

Do you want to translate? The [guide for translators](translating.md) needs none of that.

## Repository layout

```
mnemosynce/
├── src/
│   ├── backup_server/          # Core backup engine (no Flask dependency)
│   │   ├── backup_task.py             # Orchestrates one task: backup → retention → sync → space
│   │   ├── config_file.py             # Reads and validates backup_config.yml
│   │   ├── database.py                # The run history in SQLite (LogDB)
│   │   ├── dumps.py                   # Writes the dump command from a database and its names
│   │   ├── excludes.py                # What the backup of a task leaves out
│   │   ├── look.py                    # One look in a source, for all that is looked for
│   │   ├── look_in_source.py          # Lists a source and reads first bytes, here and over SSH
│   │   ├── remote_snapshots.py        # Lists the snapshots and folders on the remote store
│   │   ├── remote_download.py         # Reads a file or folder there, while it is sent on
│   │   ├── snapshot_entries.py        # What is in a folder of a snapshot, in either store
│   │   ├── shell.py                   # Runs a script here or over SSH, and says why a command failed
│   │   ├── task_lock.py               # The lock of a task, one user of its snapshots at a time
│   │   ├── recognise.py               # Finds the databases and apps in a source
│   │   ├── proposals.py               # What to do about each of those
│   │   ├── virtual_disks.py           # Finds the large virtual disks in a source
│   │   ├── large_files.py             # Finds the large files that keep changing in the snapshots
│   │   ├── large_file_choices.py      # Which of those to ask about
│   │   ├── space.py                   # Counts where the space goes, locally and over SSH
│   │   ├── retention.py               # Which snapshots are kept, for the script and the pages
│   │   ├── pins.py                    # The pinned snapshots of a task, for the scripts and the pages
│   │   ├── restore.py                 # Puts a file or folder of a snapshot back in its source
│   │   ├── remote_restore.py          # The same from the remote store, which it fetches first
│   │   ├── export_file.py             # The encrypted export of a server: makes and opens it
│   │   ├── settings_copy.py           # The copy of the settings on the remote store
│   │   ├── check.py                   # Checks a snapshot against the remote store or the source
│   │   ├── trial.py                   # Fetches a few files from the remote store and compares them
│   │   ├── trial_run.py               # How a trial runs, whatever it tries
│   │   ├── settings_trial.py          # Fetches the copy of the settings and opens it
│   │   ├── sqlite_trial.py            # Which files of a snapshot are SQLite databases, and whether a copy of one is sound
│   │   ├── trial_log.py               # The trials in the run history
│   │   ├── stop.py                    # Stops a run that is going, from the web UI
│   │   ├── mail_server.py             # Gmail or any SMTP server, from the environment
│   │   ├── notify.py                  # Push notifications: ntfy, Gotify or a webhook
│   │   ├── language.py                # The language of what is sent, and reading translations
│   │   ├── messages.py                # What the engine wrote down, in another language
│   │   ├── email_message.py           # Makes an email from its two templates
│   │   ├── email_report.py            # Composes and sends the HTML status email
│   │   ├── weekly_summary.py          # Composes the weekly summary email
│   │   ├── run_warning.py             # Composes the notification of a run that failed
│   │   ├── stale_warning.py           # Composes the email and notification when backups stopped
│   │   ├── store_warning.py           # Composes those when a store fills up
│   │   ├── check_report.py            # Composes those of a check that found a fault
│   │   ├── trial_report.py            # Composes those of a trial that failed
│   │   ├── logging_config.py          # JSON structured logging setup
│   │   ├── main.py                    # CLI entry point
│   │   ├── backup.sh                  # rsync snapshot script
│   │   ├── delete_old_backups.sh      # Retention policy script
│   │   ├── sync_backup_to_remote.sh   # Remote sync script (uses the managed ssh_config)
│   │   ├── translations/              # The engine's texts: a messages.po per language
│   │   └── templates/                 # Jinja2 email templates
│   ├── config/
│   │   ├── config.py           # Flask config classes (Dev / Test / Production)
│   │   ├── files.py            # Writes a file whole, or not at all
│   │   ├── key_hosts.py        # Which hosts each SSH key is for; writes ssh_config
│   │   └── version.py          # The version that runs
│   └── web/
│       ├── app.py                     # Flask application factory
│       ├── auth.py                    # Login/logout + login_required decorator
│       ├── login_limit.py             # A limit on failed logins
│       ├── csrf.py                    # Protection against cross-site request forgery
│       ├── redirects.py               # Where to go after a form, without open redirects
│       ├── scheduler.py               # APScheduler singleton: when each task runs
│       ├── runs.py                    # Runs backups, checks, trials and restores, one at a time
│       ├── run_kinds.py               # What differs between a run of checks and one of trials
│       ├── run_state.py               # Thread-safe live run progress (SSE source)
│       ├── clock.py                   # The server's time zone, for schedules and pages
│       ├── missed_runs.py             # Heartbeat, interrupted and missed runs
│       ├── monthly_check.py           # Plans the monthly check of the snapshots, and the trials after it
│       ├── checks.py                  # What the monthly check checks, and tells of a check that found a fault
│       ├── trials.py                  # What is tried of a restore, and what the pages say of it
│       ├── weekly_summary.py          # When the weekly summary goes out
│       ├── stale.py                   # Which tasks are late, and the warning
│       ├── store.py                   # The stores' pace, and the warning before one is full
│       ├── tell.py                    # Sends a warning by email and as a notification
│       ├── mail.py                    # The mail and notification settings of the app
│       ├── health.py                  # /health and /health/backups
│       ├── dashboard_data.py          # Read-only SQLite queries for the dashboard
│       ├── dashboard_now.py           # The line at the top of the dashboard
│       ├── snapshot_browser.py        # Browse, download and find in the snapshots
│       ├── zip_archive.py             # A zip archive, written while it is sent
│       ├── snapshot_folder.py         # A folder of a snapshot, of either store, for a page
│       ├── snapshot_stores.py         # The two stores and the tasks, for the pages with snapshots
│       ├── remote_browser.py          # Looks on the remote store for a page, a few at a time
│       ├── snapshot_compare.py        # What changed between two snapshots
│       ├── snapshot_chart.py          # The chart of a task's snapshots
│       ├── task_form.py               # A task as form fields
│       ├── settings_form.py           # The general settings as form fields
│       ├── config_file.py             # Reading backup_config.yml, and what is wrong with it
│       ├── config_save.py             # Checking and saving the configuration, for every page
│       ├── config_forms.py            # What the forms do around that, for their page and the wizard
│       ├── keeping_less.py            # The snapshots that go when the configuration keeps less
│       ├── large_in_source.py         # What a page says of a large file that keeps changing
│       ├── retention_form.py          # The numbers of the retention as form fields
│       ├── config_text.py             # Writing settings into the file, and what the forms share
│       ├── i18n.py                    # The language of a page, dates and numbers
│       ├── messages.py                # What the engine says, in the language of the page
│       ├── translations/              # The web UI's texts, and update.py for these and the engine's
│       ├── config_history.py          # Every version of backup_config.yml, kept on each write
│       ├── transfer.py                # Puts an export of another server in place
│       ├── not_exported.py            # What an export of the settings does not hold
│       ├── settings_copy.py           # Sends the copy of the settings after a change
│       ├── ssh_keys.py                # The SSH keys there are, and the host keys that are trusted
│       ├── machines.py                # The other machines, and how far each is, for the Machines page
│       ├── setup_guard.py             # setup_complete_required decorator
│       ├── setup_state.py             # The setup checks, and setup_state.json
│       ├── docs.py                    # The help links, and the help under /help/
│       ├── vendor.py                  # The libraries the web UI serves itself
│       ├── version.py                 # The release page of the version
│       ├── routes/                    # Flask blueprints (one file per feature area)
│       ├── static/                    # CSS, scripts, libraries and images
│       └── templates/web/             # Jinja2 page templates
├── tests/                      # pytest suite; the functional tests run over SSH in Docker
├── docker/Dockerfile
├── docs-site/                  # This documentation
│   ├── build_help.py           # The user guide alone, as the help in the image
│   └── screenshots.py          # The screenshots of the web UI in the user guide
└── pyproject.toml
```

## Key design decisions

**Backup engine is Flask-free.** `src/backup_server/` has no Flask imports. It can be run directly from the CLI (`python -m backup_server.main config.yml`) or called from the web scheduler. This keeps the engine independently testable and deployable.

**Single SQLite database, two access paths.** `LogDB` (in `backup_server/database.py`) writes run results; `dashboard_data.py` (in `web/`) reads them with separate read-only queries. Both access the same `log.db` file but are never imported together. The [data model](data-model.md) describes its tables.

**Live progress via SSE.** `RunState` in `run_state.py` is a module-level singleton shared between the thread of the run (writer) and the Flask SSE endpoint (reader). A `threading.Lock` guards all mutations. The SSE stream in `progress.py` polls `RunState` at 300 ms intervals and pushes `line` and `state` events to the browser.

**Setup state is derived from disk.** The four readiness checks are re-derived from the filesystem on every request. The two facts that can't be inferred from disk, which remote hosts passed a connection test and that setup was finished, are kept in `setup_state.json` in the data folder, so they hold for every browser and survive a new login or a restart.
