---
icon: lucide/flask-conical
---

# Testing

Mnemosynce uses `pytest`. All tests live in `tests/` and run without a real backup server, real SSH connections, or real SMTP.

## Running the tests

```bash
# Fast — no real scripts or network
uv run pytest -v -m "not functional"

# With coverage
uv run pytest -v -m "not functional" --cov=src --cov-report=term-missing

# Functional tests — whole tasks over SSH, against an SSH server in a container (needs Docker)
uv run pytest -v -m functional
```

The CI pipeline (`.github/workflows/tests.yml`) runs `pytest -m "not functional"`, the functional tests, the [accessibility tests](#checking-accessibility), and `ruff check src tests`, each in a job of its own.

### Functional tests

`test_functional.py` runs whole tasks with `BackupTask.start()`, the real scripts, rsync and ssh, as the app runs them. For the tests over SSH it starts an SSH server with rsync in a container, from the base image in `docker/Dockerfile`, with a user that logs in with a key made for the run, and an SSH config with that key and the server's host key, as the web UI writes one. The server does not answer ping (`--sysctl net.ipv4.icmp_echo_ignore_all=1`), as Windows with its default firewall does not, so every test over SSH shows that SSH decides. A task then backs up a folder on that server, with a `before_backup` command run there over SSH, and syncs to a remote store on it. The tests check the snapshots on both ends, a second run on the same day, a failing `before_backup`, and a remote store that is off (an address in TEST-NET-1): the sync fails within the connect time limit, with a reason that names ping and SSH. After a sync they check the count of the remote store over SSH, with the BusyBox tools of the Alpine image.

`test_dump_settings_databases.py` runs the commands written from [dump settings](backup-engine.md#dump-settings) against containers of the official images of PostgreSQL, MariaDB, MySQL, MongoDB and Redis: it makes a table or key, runs the command, and restores the dump into a new container, where the data must be back. The commands for a database on the host run inside the database's container, which stands for the host, with `~/.pgpass` or `~/.my.cnf`. A failing dump must leave the last good one. These need Docker alone, as `docker exec` needs no network, and pull the five images.

They need Docker, `ping`, `ssh`, `ssh-keygen`, `ssh-keyscan` and `rsync`. Without them the tests over SSH are skipped, with the reason; with `MNEMOSYNCE_FUNCTIONAL_REQUIRED=1`, as the CI job sets, they fail instead. The container is removed when the tests end.

### Checking accessibility {#checking-accessibility}

The measure is [WCAG 2.2](https://www.w3.org/TR/WCAG22/), level AA. `test_accessibility.py` opens every page of the web UI in a headless Chromium, on the demo data of the [screenshots](web-app.md#screenshots-in-the-user-guide-docs-sitescreenshotspy), in the light and the dark theme:

```bash
uv run --extra screenshots playwright install chromium   # once
uv run --extra dev --extra screenshots pytest -v -m accessibility
```

Without Playwright, its Chromium or `unshare` these tests are skipped; with `MNEMOSYNCE_ACCESSIBILITY_REQUIRED=1`, as the CI job sets, they fail instead. `-k light` and `-k dark` run one theme, so the two can run at the same time. For each page they check:

- what [axe-core](https://github.com/dequelabs/axe-core) finds (`tests/axe`), on a desktop and at a width of 320 pixels, where the page may not scroll sideways;
- that Tab gets to everything that can be used and out again, and that the focus shows;
- that whatever has a `title` can have the focus, so its hint is not there for a mouse only.

Then they start a backup, find a file and restore it, and go through the setup wizard with the keyboard alone, check what a screen reader is told while a backup runs, and check each colour of badge, text, message and button, also those the demo data does not show. A new page goes on the list `PAGES`; `test_every_page_is_on_the_list` runs with the ordinary tests and fails until it does.

The last parts of `test_calmer_snapshots.py` and `test_buttons.py` run with them, on the same demo data. `test_connections_in_browser.py`, `test_several_dumps_in_browser.py` and `test_first_setup.py` do too, as they need the same Chromium, but not the demo data: the last starts on an empty data folder, logs in, fills in the forms of the setup wizard and starts the first backup, with the real rsync into two local stores. It does so in English and in Dutch, and checks the copies in both stores and that no page with the YAML editor was needed. The step for the machines is not in it, as it is skipped for local stores.

A program finds only part of the problems. **After a change to how a page works**, try it by hand:

- With the keyboard: Tab, Shift+Tab, Enter, Space, the arrow keys and Escape. Is the order the one you read in, and do you always see where you are?
- With a screen reader, such as Orca on Linux (Super+Alt+S), NVDA on Windows or VoiceOver on a Mac (Cmd+F5): does each button and field say what it is, and do you hear what happened after you used it?
- At 200% zoom and on a phone.

### The upgrade test

`test_upgrade.py` holds [what stays stable](../user/updating.md#what-stays-stable) to its word. `tests/upgrade/<tag>/` keeps the data of a release as that release made it: the data folder, the local and the remote store with their snapshots, the sources, and `expected.json`, what the release wrote. Per release it starts this version on a copy and checks that the configuration still passes the editor and `ConfigFile`, the schedules still run, setup is still finished, the runs, restores, checks, failed and missed runs are still in the history, the versions of the configuration and the keys with their hosts are still there, every page opens, the snapshots show, and every task still runs, with real rsync, on top of the release's snapshots, without a report email. Of a release that has them it also checks that the trials of a restore still say how they went, that the pins are still there, also after a run and on the remote store, and that the copy of the settings is made again without choosing a password.

`tests/upgrade/make_data.py <tag>` makes that data. It checks the tag out in a git worktree and runs the release's own code in the release's own environment (`uv run --project`), as a user would end up with it: a configuration saved by the wizard and edited, a schedule, a finished setup, an SSH key tied to a host and a trusted host key, two real backups of two local tasks to a remote store on a local path, a failed run, a missed run, a restore, and a monthly check. A release that has them also gets a pinned snapshot, a recovery password for the copy of the settings, and a trial of a restore of each task and of that copy. The folder it ran in becomes `@ROOT@` in every text file, which the test replaces with its own; the run history keeps the paths it stored. The private keys are not kept, so no key is committed and the secrets scan stays quiet: the test puts a new key pair where each one was. The key in `settings_copy.json` is left out in the same way, and its password is random and kept nowhere, so nobody can open the copy that is committed. `.gitignore` lets `tests/upgrade/` keep `log.db`, the logs and `excludes.lst`.

When a release leaves something new behind, add it to `make_data.py`, in `expected.json` and to the test, before the data of that release is made.

**After each release**, run it for the new tag and commit the result with the next change, so the next version is tested against it:

```bash
uv run python tests/upgrade/make_data.py v1.0.0
```

From 1.0 on, the data of every release of the major version stays; data from before 1.0 may go when a release no longer needs to read it.

### Checks on a pull request

Every pull request runs these checks, and the repository's ruleset for `main` requires all of them to pass before it can be merged:

| Check | Workflow | What it does |
| ----- | -------- | ------------ |
| `tests` | `tests.yml` | `pytest -m "not functional"` |
| `functional` | `tests.yml` | `pytest -m functional`, against an SSH server in a container (see [Functional tests](#functional-tests)) |
| `accessibility` | `tests.yml` | `pytest -m accessibility`: every page in a browser, in both themes (see [Checking accessibility](#checking-accessibility)) |
| `lint` | `tests.yml` | `ruff check src tests` |
| `packages` | `security.yml` | Trivy on the Python packages the image installs |
| `cdn-libraries` | `security.yml` | The web UI's libraries in `static/vendor`: their files against their checksums, and `npm audit` on their versions. The name is from when they came from CDNs |
| `workflows` | `security.yml` | zizmor on `.github/workflows` |
| `secrets` | `security.yml` | gitleaks on the whole git history (see [Secrets](#secrets)) |
| `docs` | `docs.yml` | `zensical build --strict` of the documentation, `build_help.py --strict` of the help, the tests of the help links and the help's build (`test_help_links.py`, `test_help_in_the_app.py`), and the documentation's own checks (`test_docs.py`: the navigation names every page, every picture is there, every environment variable is described, the data model names every table, the help says its version) |
| `image-scan` | `image-scan.yml` | Builds the Docker image, without pushing it, and scans it with Trivy as the Docker workflow does before it publishes one |
| `analyze (python)`, `analyze (javascript-typescript)`, `analyze (actions)` | `codeql.yml` | CodeQL on the Python code, the JavaScript of the web UI and the workflows; the ruleset also requires its results to show no error or high security alert |

They run on every pull request, not also on each push to its branch, which would run them twice on the same commit. A pull request that changes only documentation skips `tests`, `functional`, `accessibility` and `image-scan`: documentation is `docs-site/docs`, `docs-site/zensical.toml`, `docs-site/build_help.py` and the Markdown files in the repository's root, and anything else, `.github/` included, runs everything. A small job in each workflow, with the check `changes-tests` or `changes-image`, asks the action `changed-paths`, shared with the other projects in [mark-me/.github](https://github.com/mark-me/.github/tree/main/actions), which reads what the pull request changes from the merge commit it checks out, and the four jobs run only when it answers `true`. A job skipped that way reports success, so the required check is not left waiting, as it would be with a paths filter on the workflow's trigger. The checks `changes-tests` and `changes-image` are required too: when one fails, the jobs after it are skipped, and would count as passed. What a change to the guide can break in the app, the `docs` check covers on every pull request. CodeQL runs on every pull request, documentation only too: its matrix jobs, skipped by a condition, would not report the names of their checks.

The Docker workflow (`docker-image.yml`) runs `tests.yml` and `security.yml` again on the `test` branch, on a release tag and in the weekly rebuild of the newest release, always in full, and builds and publishes the image only when they pass. A merge to `main` makes no image ([D6](../project/decisions.md#d6)). So a pull request that skipped the tests is tested in full on `test` or at the release. One build runs per branch or tag at a time: on a branch a newer build waits for the one running, and only on a release tag does it cancel it.

### Secrets

The security scan (`.github/workflows/security.yml`) checks the whole git history for committed secrets, such as private keys and API tokens, with [gitleaks](https://github.com/gitleaks/gitleaks), on every pull request, on `main` and weekly. It uses gitleaks' own rules: a `.gitleaks.toml`, a `.gitleaksignore` or a `gitleaks:allow` comment in the repository is not read, so a pull request cannot hide a finding. The log shows the file, line and commit, never the secret.

To check before pushing, with [gitleaks installed](https://github.com/gitleaks/gitleaks#installing):

```bash
gitleaks git --redact --verbose .      # the commits
gitleaks dir --redact --verbose src    # files not committed yet
```

`dev-data/` holds test SSH keys; it is in `.gitignore`, so it never reaches the repository and the CI scan does not see it. A local `gitleaks dir .` reports them.

This scan catches secrets committed by accident; it is not a barrier a pull request cannot pass. A pull request runs its own copy of the workflow, so one that changes `.github/` can skip the scan, which is why changes there need a careful review. GitHub's secret scanning with push protection, enabled for the repository, runs on GitHub's side, whatever the workflows say, and blocks a push that contains a secret it recognises.

A secret that was pushed has to be revoked and replaced: removing it in a later commit leaves it in the history, where the scan keeps finding it.

---

## Test files

| File | Covers |
|------|--------|
| `test_backup_task.py` | `BackupTask` — excludes file, subprocess runner, step status, error handling |
| `test_code_groups.py` | The [groups of modules](architecture.md#groups) in `code_groups.py`: every module in one, what each uses, the exceptions still needed, and no new circle of modules; and the reading of the imports itself, on code made for it |
| `test_code_diagram.py` | That the [diagram and the tables of the groups](architecture.md#groups) are those of the code of today, and how `code_diagram.py` makes them |
| `test_not_exported.py` | The list of what an export of the settings does not hold: every environment variable of the user guide is on it, and a page names a variable without what is in it |
| `test_config_problem.py` | Telling that the configuration cannot be used: what is told for each mistake, by email and notification, once a day, by a run and when the app starts, and nothing of the file in it |
| `test_config_reading.py` | What every page does with a configuration that is missing, empty or cannot be used: where it goes, what it says is wrong, and that no save writes over it |
| `test_config_saves.py` | Every way to save the configuration: the file afterwards, the version in the history, the message, the next page and the jobs; what is refused; and that no page uses the inner functions of another |
| `test_config_file.py` | `ConfigFile` — valid config, missing keys, optional fields |
| `test_database.py` | `LogDB` — table creation, inserting runs, last-success query |
| `test_recorded_steps.py` | What a run writes down of each step, for every way it can end: the record, the events for the progress view, and when `on_change` hears of it |
| `test_warning_emails.py` | What the emails that are sent on their own have in common: who gets them, escaping, and the layout |
| `test_email_report.py` | `enrich_task_status`, `EmailReport._compose_mail`, SMTP send, attachments |
| `test_language_of_emails.py` | The language of the emails: each one word for word in English and Dutch, from `email_samples.py` against the files in `tests/emails`, and that the report, the warnings, the weekly summary, the test email and a mistake in the configuration are sent in the language that is set, with the attached logs as they are |
| `test_email_reports.py` | The mail server's settings, SSL and STARTTLS, `email_when` in the engine, the email test and the card that names the server, and the weekly summary and when it goes out |
| `test_mail_without_password.py` | A mail server without a login: the settings and those that clash, sending through a small SMTP server without encryption, the test email, the General page and **Run now** |
| `test_language_of_messages.py` | The language of what is sent: every notification word for word in English and Dutch, from a run and from the warnings of the web app, one that does not exist, a mistake in the configuration, and the setting on the General page and in the setup wizard; and that the engine uses nothing of the web UI |
| `test_push_notifications.py` | Each service against a small HTTP server, the settings and what is said when they are wrong or the service refuses, without the address or token, a run and each warning with email, without it and with email down, no repeats every hour, email that is left out, the dashboard's warning and the test button |
| `test_one_run_at_a_time.py` | One run at a time, for backups, checks, trials, restores and the monthly check: a scheduled run waits and a button is refused, whatever is going; everything started at once goes one by one; the place is given back after a run that is done, stopped or failed on an error, and when it could not start; a stop reaches the run that was meant and not the one that waits, and a restore not at all, and ends the monthly check between two tasks too; a restart closes what was going of each kind; `runs.py` uses nothing of `scheduler.py`, and each lock is used only in its own module |
| `test_stop_backup.py` | Stopping a run: a command and all it started end, by force only when told to; whole runs with the real scripts and rsync, stopped in each step, during a second backup of a day and while the remote is listed, with every snapshot whole and the next run a success; no report, unless an earlier task failed; the figures, an older database and the weekly summary; the Stop of both pages, a late click, the history; the question and the result in Node; a retention killed halfway, and folders without write permission |
| `test_stale_backup_warning.py` | The last whole success, the limit from the schedule and `stale_after_days`, which tasks are late, the warning emails and when they go out, the dashboard's warning |
| `test_health_check.py` | `/health` and `/health/backups`: without a login, the scheduler's heartbeat, the setup, late tasks by the dashboard's rule, a broken config, answers that name no task |
| `test_retention_policy.py` | The policy of the configuration: without one the same snapshots stay as in v1.8.0 on every day of eight years, the script against `retention.py` with several policies, the numbers of a task, of all tasks and the defaults, what is refused, a wrong clock with few snapshots, whole runs that remove on both stores, and the pages by the policy of the task |
| `test_keeping_less.py` | The four numbers in both forms, what goes by a new configuration, and the question before a save that keeps less: on each page that saves, asked again when more would go, together with another store, a version put back, and in a browser with the keyboard and on a phone |
| `test_pins.py` | Pinned snapshots: the file and what is refused, whole runs in which a pinned snapshot stays in both stores and goes once unpinned, no backup on the day of a pinned one, a file that cannot be read, a new local store that leaves the pins on the remote store, the report, and the pages, also in a browser with the keyboard and on a phone |
| `test_storage_insight.py` | Counting the space against `du`, what a snapshot added and would free, the retention rules against `delete_old_backups.sh`, the space step, storing a count, a count that was interrupted, the *Space* column and the task's page |
| `test_local_store.py` | The pace of the local store, its backups and other data, `store_warning_days`, the warning emails and when they go out, the dashboard's card and warning |
| `test_snapshot_browser.py` | The Snapshots pages: only the configured tasks and their dated snapshots, folders first, links shown and not followed, paths that would leave the snapshot refused, downloading a file and a folder as a zip with what was left out, the zip sent while it is written, and the limit on archives at once |
| `test_snapshot_chart.py` | The chart of the snapshots: the rule and width of each bar, the totals per rule, when the oldest bar is cut off, snapshots that are not counted, and the page |
| `test_find_a_file.py` | Finding a file: the versions of a file by inode across snapshots with hard links, a changed file and one gone and back, links and runs in progress not searched, the limit on files, the NDJSON stream with its links, a query that is refused, one search at a time and its place given back when stopped, and the script with `node --check` |
| `test_snapshot_changes.py` | Comparing two snapshots with hard links: added, changed and removed files, a change of rights only, links by target, a file that became a folder, the counts per folder, a folder on its own and in one snapshot only, the limit on files, the Changes page and its stream, paths and snapshots refused, and one comparison or search at a time |
| `test_restore_to_source.py` | Restoring with real rsync to a local source: where a path goes back to, the rights and times, replacing without deleting, keeping the current version beside it, folders that are gone, a folder it may not write to and a read-only mount, a folder in the place of a file, a restore that fails halfway; a remote source with the commands over SSH, a user without write rights and a host that cannot be reached; the Restore page and its buttons, paths refused, a restore through the web app into the run state and the history without counting as a backup, one run at a time with backups, the task's lock, an interrupted restore, and the login |
| `test_snapshot_check.py` | Checking a snapshot with real rsync: against the remote store, missing, extra and different files and a link, rights and times left out, a snapshot not sent or sent to another destination, the command over SSH; against the source, a damaged file told apart from a changed one, added and removed, the excludes, a source that cannot be read; the snapshot never written, a file that cannot be read, the limit on differences, stopping; storing checks; a check through the web app into the run state, the history, the result page and the Snapshots page, without counting as a backup, one run at a time, the task's lock, stopping from the progress view, an interrupted check, and the login; the monthly check's hour, its snapshots and switching it off; the emails, and the checks in the report after a run and in the weekly summary |
| `test_trial.py`, `test_trial_databases.py`, `test_settings_trial.py` | Trying a restore with real rsync, over SSH and from a folder: which files are picked, what is found missing, different or not readable, the SQLite databases, the copy of the settings, stopping, and that nothing is left behind or written |
| `test_monthly_trial.py` | The trial of a restore in the web UI: the log, the button with a real trial, the copy of the settings with it, the run after the monthly check and what is left of it after a restart, one setting for both, the page of a trial, the dashboard, and what is told at once and in the reports |
| `test_calmer_snapshots.py` | The list of snapshots: one menu each, what is switched off and why, the folded comparison; and in a browser (marked `accessibility`) the menu with the keyboard, its download, a link to the comparison, and the first snapshots in sight on a computer and a phone |
| `test_help_in_the_app.py` | The help links with and without the built help and with `DOCS_URL`, serving the help under `/help/` without a login and nothing outside it, and `build_help.py`: the user guide only, its configuration, and refusing a page that loads from outside |
| `test_remote_store.py` | The script that counts the remote store, run with `sh` against `count_task`, reading its output and errors, the count over SSH and on a local path, no count after a failed sync, storing it apart, the remote card, pace and warning, and the remote section of the task's page |
| `test_main.py` | `main()` end-to-end with fakes, log cleanup, password reader |
| `test_setup_wizard.py` | `setup_state`, `setup_guard`, wizard routes |
| `test_dump_settings.py` | Dump settings: the settings checked in the engine and the config editor, the recipe's command for each database with names and paths quoted, where the dump goes and `to`, an SQLite file left out of the backup, the command logged and one written by hand not, the editor showing the command, and SQLite for real with `sqlite3` and with Python, in a backup whose snapshot holds the copy and not the database |
| `test_several_dumps.py` | `before_backup` as a list: what is refused, in English and Dutch, the order and where it stops, the one that failed named and a command of one's own not logged, the time limit together, a real run with two SQLite files, the form's values, and the file keeping its comments |
| `test_several_dumps_in_browser.py` | *Add another* and *Remove* on the task form with the keyboard, where the focus goes, and what a save writes, in a browser (marked `accessibility`) |
| `test_look_in_source.py` | The general part of a look: only what was asked for is listed, and files are told apart by how they begin, also with a name full of odd characters |
| `test_remote_store_pages.py` | The pages of the remote store: no page connects by itself, what is there, why it cannot be had, a slow machine, and a local store that is gone; in a browser, walking the folders and back, and a store that does not answer |
| `test_remote_download.py` | Downloading from the remote store, with the `tar` of this machine and with BusyBox: names full of signs, what is left out, and a connection that breaks, also as gunicorn serves it |
| `test_remote_restore_page.py` | Restoring from the remote store in the web UI: the page and the room it names, both steps in the progress, stopping it and the history; in a browser, from a folder to the restored file with the keyboard |
| `test_remote_restore.py` | Putting back from the remote store, with the store and the source here and through a stand-in for `ssh`: names full of signs, a source that stays as it was when the connection drops, a file cannot be read or it is stopped, too little room, and what is tidied up |
| `test_remote_snapshots.py` | Looking in the snapshots on the remote store, in a folder here and through a stand-in for `ssh`: which there are, names full of signs, that a path or a link never leads outside a snapshot, and why it could not look |
| `test_large_files.py` | Large files that keep changing: which file is one, against `du`, what is noted with a backup and forgotten once it is left out, and virtual disks in a source by their name and first bytes, in `bash`, `dash` and BusyBox, and as `qemu-img` writes them |
| `test_large_file_choices.py` | Leaving out or keeping a large file: the pattern leaves out that file only, whatever its name, in a real backup; which files are not a question; `keep_large_files`; and what the form, the Tasks page and the space page get |
| `test_recognise.py` | Looking in a source for databases and apps: the files that say each one is there, its parts, what the task leaves out or dumps already, the container, a folder that may not be read, no password asked for, and a source or a Docker that is too slow |
| `test_recognise_real.py` | The same in the folders that real databases, Vaultwarden and Forgejo write, in containers of their images, and a task made with the proposals for PostgreSQL and Vaultwarden: its backup, and the dumps put back (marked `functional`) |
| `test_proposals.py` | What is proposed for each database and app, the same as in the guide, where there is nothing to fill in, a name of its own for each dump, and what the task form gets and says |
| `test_look_in_browser.py` | The databases in the source on the task form: *Use this* with the keyboard adds to what is there, looking again, and a save while it looks; and the Tasks and Machines steps of the setup wizard, there to the task and back; and *Look for databases* on the Tasks page, with a machine that is off, and stopped, in a browser (marked `accessibility`) |
| `test_bandwidth_limit.py` | `sync_bandwidth_limit`: the values rsync takes and the ones refused, in `ConfigFile` and the config editor; the task's limit before the one at the top; `main` and `BackupTask` passing it on; `--bwlimit` on every rsync to the remote store and none without a limit; a sync slowed by it with real rsync; the speed and the limit in the progress file |
| `test_run_progress.py` | Progress bars: `RunState` tasks and sync progress, the engine's progress events, backup estimates, the sync script's progress file, state events on the stream |
| `test_screenshots.py` | The screenshots in the user guide: each one shown is there in its theme, light followed by dark, every file shown and made by `docs-site/screenshots.py`, and within the size limit; see [screenshots in the user guide](web-app.md#screenshots-in-the-user-guide-docs-sitescreenshotspy) |
| `test_upgrade.py` | The data of each earlier release in `tests/upgrade/`, made by that release: the configuration, the schedules, the setup, the run history, the configuration's history, the keys, the pins and the copy of the settings still there, every page opening, and every task still running on the release's snapshots; see [the upgrade test](#the-upgrade-test) |
| `test_schedule_enabled.py` | When a schedule runs: a cron expression and `enabled: true`; the task's own schedule or else the global one; the scheduler and the monthly check agreeing; the editor refusing a schedule without `enabled` |
| `test_move_server.py` | Exporting and importing to move to another server: the format, encryption and its parameters, a wrong password, a damaged file and a newer version refused, only known members read, what an import writes and keeps, and the pages |
| `test_task_form.py` | The task form: the values from a task and into one, the checks as you type, writing a task while keeping the file's comments and layout, deleting, and the pages |
| `test_settings_form.py` | The form for the general settings, without its page: the values from the configuration and back, writing only the lines of a setting that changed, taking an empty one out, and refusing a file that is not valid YAML, with the line |
| `test_wizard_stores.py` | The first step of the setup wizard: the file it writes, coming back, what is missing, a file that cannot be read, and no finished setup, backup or warning without a task |
| `test_first_setup.py` | From the first page of an empty installation to its first backup, in a browser, in English and Dutch. When that backup does not end, the test says what it is doing |
| `test_remote_locations.py` | What counts as a folder on another machine: one table of paths, put to the engine, the forms, the setup, the Machines page, the editor, the connection test, the sync script and rsync itself |
| `test_connections.py` | The four SSH actions of the Machines page and the setup wizard: testing a connection, trusting a host key, installing a key and making a folder; what each does on the machine, and what it says when it is refused, off, too slow or something is missing. The machine is `other_machine.py`, the fixture `pc`: stand-ins for `ping`, `ssh`, `ssh-keyscan` and `sshpass` that really run what is asked there |
| `test_machines.py` | The Machines page: which machines it shows, the key each is offered, what is missing and when a card is folded, making a key for a host, that opening it contacts no machine, and the old addresses; and the Machines step of the setup wizard: coming back to it, going on once all is ready, and an installation that is halfway |
| `test_connections_in_browser.py` | The buttons for these actions on the Machines page, where a machine is made ready from its card, and in the setup wizard, which has the same card, and the tests of the email and the notifications on the General page, in a browser (marked `accessibility`) |
| `test_wizard_tasks.py` | The tasks step of the setup wizard: the first task and another, editing one, what is missing, when the form cannot be used, a dump that was filled in, which sources are looked in, and the comments in the file when the wizard is done |
| `test_activity_page.py` | The Activity page: what the top and the history show, the old addresses, the history alone as the page fetches it; and in a browser (marked `accessibility`) a run that starts and ends while the page is open, with what was unfolded and the focus kept |
| `test_menu.py` | The menu: its items and their order, the page it marks for each address, what the page of the configuration file says about itself, and *Settings* with the keyboard on a phone (marked `accessibility`) |
| `test_shorter_forms.py` | *More settings* on the task form and the General page: what the closed part says for each field in it, an error that opens it, and a save; and in a browser (marked `accessibility`) that a new task fits on the screen of a laptop, that each hint is one line, and the part with the keyboard |
| `test_general_page.py` | The General page: the settings and defaults shown, a save, when reports are emailed, what is refused and told as you type, the links to the tests, and a file that is not valid YAML |
| `test_schedule_keeps_the_file.py` | The Schedule page and the configuration file: only the lines of the global schedule change; a task takes a schedule and loses it, however it is written; a file that is not valid YAML stays as it is and that is told |
| `test_schedule_page.py` | The Schedule page: every task once with its schedule and next run, the way to the task form and back, what a change of a task's schedule does to the file and the jobs, a schedule that is switched off and on again; what the setup wizard says of the schedule you saved |
| `test_dashboard_now.py` | The line at the top of the dashboard, for each of its rules; the last result of each task; the recent runs on one line; the runs counted in the history, of all tasks and of one |
| `test_count_from_now.py` | Counting the runs in the history from a moment: for one task and for all, counting every run again, and that nothing else changes and no run is gone |
| `test_dashboard_steps.py` | The badges of the steps in the recent runs: the step that failed, those that were skipped after it, and those of a run that was interrupted or stopped |
| `test_wizard_and_pages.py` | The machines with their keys and tests, and the configuration editor, on their own page and in the setup wizard: the forms, fields, buttons and messages of both in every state, and that what they share is in one template |
| `test_wizard_bar.py` | The bar with the steps of the setup wizard: the step on the page is marked, whatever is done, and each step that is done says so |
| `test_forms.py` | No template has a form inside a form, which a browser leaves out; *Discard changes* in the configuration editor and *Remove* in the setup wizard submit their own form |
| `test_translations.py` | Every text of the web UI and of the engine can be translated and has its Dutch, with the explanation there is, and a translation has the same values and markup; a language that falls behind shows English, and is offered only once nine tenths is translated; a line in the files is not wrapped; the language of the browser and the choice, dates, sizes and numbers, and `i18n.js` run with node |
| `test_empty_source.py` | A source without files, with real runs: the snapshots of the day and of earlier days stay on both stores, folders and the task's own dump are no files, a source accepted once, one that never had files, and the warning on the dashboard with its button |
| `test_quotes_in_paths.py` | Real runs with quotes, spaces, a backslash and wildcards in the name of a task or the paths of the stores, with a snapshot for the retention to remove on both |
| `test_task_settings.py` | Task settings that cannot work: `excludes` as one text, a store in the source, also under another path, and, with real runs, that a wrong setting fails its own task only; what the engine and the editor refuse, and what they take |
| `test_unexpected_errors.py` | An error that nothing expected, with real runs: the task fails with the error as its reason, the tasks after it run, and the run is stored and told; output that is not UTF-8; an error at each point of a run; and a report that cannot be made |
| `test_vanished_files.py` | Files that disappear while the backup runs, with real rsync: the snapshot is made without them, on both stores, and the log names them; when nothing is left, no snapshot replaces a good one; and an error next to it still fails the backup |
| `test_why_it_failed.py` | Why a step failed, with real runs: a file that cannot be read, a snapshot the retention cannot remove, a `before_backup` command and a script that cannot start; the line of the output that says most; the reason and the log in the report, and *Failed* apart from *Skipped* in the history |
| `test_stored_messages.py` | What the engine says in English, in the language of the page: why a step has no result, how a check or restore ended, what could not be counted, what is wrong with a setting. A fixture in `conftest.py` checks in every test that a message the engine makes, or a problem it finds with a setting, is known to `backup_server/messages.py` |
| `test_accessibility.py` | Every page on the list of the accessibility test; and with a browser (marked `accessibility`): each page in both themes with axe-core, with Tab, and at the width of a phone, the colours of every state, the hints with the keyboard and by touch, what a screen reader is told of a run, and starting a backup, finding and restoring a file, and the setup with the keyboard alone |
| `test_buttons.py` | The colours of buttons in every template and script; and in a browser (marked `accessibility`) which button is filled on each page, and in the wizard's editor while something is not saved |
| `test_functional.py` | Whole tasks with the real scripts, rsync and ssh, over SSH against a server in a container; restores to a remote source: replacing, keeping the current version beside it, and a folder the login may not write to; and checking a snapshot against a remote store and a remote source (marked `functional`) |

---

## Fixtures — `conftest.py`

### `minimal_config`

Writes a valid `backup_config.yml` to `tmp_path` and returns its `Path`. Used by backup engine tests that need a real file on disk.

```python
@pytest.fixture()
def minimal_config(tmp_path):
    cfg = {"dir_backup_local": ..., "tasks": [...], ...}
    p = tmp_path / "config.yml"
    p.write_text(yaml.dump(cfg))
    return p
```

### `fake_runner`

Returns a factory for constructing `subprocess.CompletedProcess` objects with configurable `returncode`, `stdout`, and `stderr`. Injected into `BackupTask` via the `runner` parameter.

```python
@pytest.fixture()
def fake_runner():
    def make(returncode=0, stdout="", stderr=""):
        def runner(*args, **kwargs):
            return subprocess.CompletedProcess(args, returncode, stdout, stderr)
        return runner
    return make
```

### `app`, `client` and `slow_backup` (web tests)

`conftest.py` provides these for every web test, so test files use them without importing them. `app` is a Flask app on a `TestConfig` with every path in `tmp_path` and eight tasks in its config; `client` is its test client, with setup treated as complete and the Gmail check passing; `slow_backup` replaces the backup with one that blocks until the test releases it. `test_setup_wizard.py` defines its own `app` and `client`, which take precedence there.

### `app` and `client` (wizard tests)

The wizard test fixtures create a `TestConfig` with all paths pointing to `tmp_path`, construct the Flask app, and return both the app and a `test_client()`. This keeps every test fully isolated — no shared filesystem state.

```python
@pytest.fixture()
def app(tmp_path):
    cfg = TestConfig()
    cfg.DATA_ROOT   = tmp_path
    cfg.CONFIG_PATH = tmp_path / "backup_config.yml"
    cfg.DB_PATH     = tmp_path / "log.db"
    cfg.SSH_KEY_DIR = tmp_path / "ssh"
    cfg.SSH_KEY_DIR.mkdir()
    yield create_app(cfg)
```

---

## Testing patterns

### Injecting a fake subprocess runner

`BackupTask` accepts a `runner` parameter so tests never shell out:

```python
def test_start_full_success(fake_runner, tmp_path):
    task = BackupTask(
        task={"name": "T", "dir_source": "/src"},
        dir_local=str(tmp_path),
        dir_remote="user@host:/remote",
        work_dir=tmp_path,
        runner=fake_runner(returncode=0),
    )
    status = task.start()
    assert status["success"] is True
```

### Testing Flask routes with `test_client`

The wizard tests use `client.get()` and `client.post()` against a fully wired Flask app in `TestConfig` mode. Because `APP_ENV` is not `"development"` in `TestConfig`, `login_required` would normally enforce authentication — but `TestConfig` sets `TESTING = True`, which the `login_required` decorator does not check. Instead, the wizard tests rely on `APP_ENV=test` falling through the `development` bypass, so routes are accessible without a session.

!!! note
    Check `web/auth.py` if this behaviour changes — the bypass condition is `APP_ENV == "development"`. Tests that need authenticated routes should set `session["logged_in"] = True` via `client.session_transaction()`.

### Testing stored setup state

`mark_connection_tested()` and `mark_setup_complete()` use `current_app`, so call them inside `app.app_context()`. The state lands in `setup_state.json` next to the test's `CONFIG_PATH`, in `tmp_path`:

```python
def test_mark_connection_tested(app):
    with app.app_context():
        from web.setup_state import get_setup_status, mark_connection_tested
        mark_connection_tested("user@host")  # every remote host in the config
        assert get_setup_status(app)["connection"] is True
```

### Asserting redirect destinations

The wizard tests check `response.headers["Location"]` rather than following redirects, which keeps assertions fast and explicit:

```python
def test_redirects_to_setup_when_incomplete(client):
    response = client.get("/dashboard/", follow_redirects=False)
    assert response.status_code == 302
    assert "/setup/" in response.headers["Location"]
```

---

## Coverage

Run with:

```bash
uv run pytest -m "not functional" \
  --cov=src \
  --cov-report=term-missing \
  --cov-report=html:htmlcov
```

Open `htmlcov/index.html` for a line-level breakdown. The two pre-existing failures in `test_main.py` (`test_main_runs_without_real_secrets`, `test_password_reader_called_with_correct_env_var`) are caused by a missing `pythonjsonlogger` install in the bare test environment — they pass when the full dependency set is available via `uv sync --extra dev`.
