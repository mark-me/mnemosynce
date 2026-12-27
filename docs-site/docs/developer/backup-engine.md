---
icon: lucide/hard-drive-upload
---

# Backup engine

The backup engine (`src/backup_server/`) is a self-contained Python package with no Flask dependency. It can be invoked from the command line or called programmatically by the web scheduler.

## Entry point — `main.py`

```python
main(file_config="config.yml", mail_settings=None)
```

`main()` ties everything together:

1. Opens a `LogDB` connection and runs each configured task in sequence.
2. `settings_copy.make()` sends [the copy of the settings](#settings-copy), when a recovery password was chosen and the run was not stopped. Why it failed goes in the report, and does not make the run fail.
3. `_report()` tells how the run went. `_email_report()` emails the report, when the configuration has addresses, as `email_when` says: with `every_run` always; with `failures` and `weekly` only when `run_failed()` finds a task or step that failed, or an earlier run that was interrupted or missed. It builds the mail server from `mail_settings`, the environment by default (the web app passes its own copy), and passes `MailServer.send` to `EmailReport`. Settings that are missing or not valid are logged, and the run goes on: the report is not sent. A failed run, and an email that could not be sent, also give a [push notification](#push-notifications-notifypy); the notices wait for the next run when neither got through.
4. Calls `delete_logs()` to remove per-step log files.

### Stopping a run — `stop.py`

`main(stop=StopSignal())` gives a run that another thread can end with `stop()`; the web app does ([Running](web-app.md#running-runspy)). Without it, as from the command line, nothing changes.

- `StopSignal.run()` takes the place of `subprocess.run()` for the commands of `BackupTask`. The command gets a session of its own; when the run is asked to stop, the whole process group gets SIGTERM, every half second until it ended, as a script can start a program just after the first. It never gets SIGKILL, so a script can clean up; only a `before_backup` command does, after 10 seconds.
- **The retention** runs through the plain runner: it finishes first.
- **`backup.sh` and `sync_backup_to_remote.sh`** trap SIGTERM, end as soon as the program they wait for has, and leave no folder with a date that is not whole. The renames that give a snapshot its date ignore the signal, in the programs they start as well. The sync never decides on a list that a stop cut short: `contains()` starts no program, and each list is followed by `end_when_stopped`.
- **The space** is counted in Python: `count_task(check=stop.check)` looks at every file, and `Stopped` ends it.
- `BackupTask` looks between the steps. The step it ended has *Stopped during this step* as `skip_reason`, the steps after it *Not run: the run was stopped*; the status has `stopped`, and `success` is False. A command that failed after the stop is never a success, whatever its stderr says. When only the count was stopped, the status is that of the run it was.
- `main()` starts no other task, and calls `_report()` only when a task that ended before the stop failed, for those that ended. Notices and checks wait for the next report.

`tests/test_stop_backup.py` stops whole runs in each step, with the real scripts and rsync.

## The mail server — `mail_server.py`

`mail_server(env, sender)` reads the settings in [the mail server](../user/notifications.md#the-mail-server) from a mapping and returns a `MailServer`: `host`, `port`, `security` (`ssl`, `starttls` or `none`), `user` and `password` (left out of its `repr`). With `SMTP_LOGIN=none` both are empty; `none` as security is refused without it. Without `SMTP_HOST` it is Gmail, with `sender` as the login. A setting that is missing or not valid raises `MailSettingsError`, which names it. `*_PASSWORD_FILE` is read when the password itself is not set.

`find_mail_server(env, sender)` does the work, and gives `(server, None)`, or `(None, problem)` with the same message, without an exception: a page that shows the problem to the administrator uses it, so no exception flows into a response. The message names settings and their values, never a password; for a password file that cannot be read it gives the reason from checks made before reading it (no such file, a folder, not readable, not text), not the `OSError`.

`MailServer.connect()` opens the connection with the default SSL context: `SMTP_SSL` for `ssl`, and `SMTP` plus `starttls()` for `starttls`, closed again when the server does not offer it; for `none` it is `SMTP` alone. `MailServer.log_in(smtp)` logs in, or does nothing for a server without a login; whatever opens a connection uses it. `MailServer.send(sender, recipients, message)` logs in and hands the message to the server for each of `recipients`: an SMTP server delivers to these, not to the addresses in the headers, so a copy for `email_admin` is one of them.

`MAIL_SETTINGS` names the environment variables; the web app copies them from its configuration (`web/mail.py`).

## `ConfigFile` — `config_file.py`

`ConfigFile(file_config).read()` loads and validates `backup_config.yml`. Validation checks:

- File exists.
- All required top-level keys are present (`REQUIRED_KEYS`: `dir_backup_local`, `dir_backup_remote`, `tasks`), and `email_sender` and `email_report` (`EMAIL_KEYS`) both or neither. A key that is there but empty is taken, as before v1.1.0, and the report then fails; the config editor refuses it (`email_address_errors()`). `email_addresses(config)` gives the two, or None when email is off.
- `tasks` is a list.

What concerns the whole configuration raises. A task without a name is left out and goes into `problems`; tasks that share a name go into `refused_tasks`, as one.

`config_problem.read_and_tell(file_config, settings, data)` reads it for `main()`, and for the web app when it starts, as a file that cannot be read has no schedules, and so no run that would tell. What raised, and `problems`, go into an email and a notification (event `configuration`). `config_problem` in the data folder keeps what was told and when, so the same is told once a day, not by each task's schedule. The text of the YAML parser is never told: it quotes the file, which can hold a password.

What is wrong with the other settings of a task does not raise: `task_errors(config, task)` finds it, for the engine and for the config editor. `read()` keeps it in `refused_tasks`, by the name of the task, and `main()` gives such a task a failed run with the first error as its reason (`backup_task.refused_task()`), while the others run. It checks `name` (text that can be the name of a folder), `dir_source` (text, and not the folder of its own snapshots), `excludes`, `before_backup`, `stale_after_days` and `sync_bandwidth_limit`. `text_list(value)` reads `excludes`, where one text is one item.

`remote.py` decides whether a folder is on this server or on another machine, for the engine and the web UI: `remote(location)` gives the user, the host and the path, or None for this server. The rule is rsync's: with a slash before the first colon a path is local, whatever else is in its name. Unlike rsync it needs a user. A path that starts with `~/` loses that, as a login starts in the home folder and a quoted `~` in a command is a folder of that name; the pages ask for it `as_written`. `rsync_place(location, *names)` gives a folder or file in it as rsync takes it, for what fetches from the remote store or sends the copy of the settings to it. The sync script has the same rule in a pattern of its own, and `test_remote_locations.py` puts the same paths to both and to rsync.

`locations.py` tells whether a store lies in a source: by their real paths on this server, by host and path on another machine. In Docker one folder is often mounted under two paths, such as `/srv` as `/source` and `/srv/backups` as `/backups`: `/proc/self/mountinfo` gives the folder of the disk behind each mount, and so the other paths of the store. Such a path only counts when it is the same folder (`os.path.samefile`), so nothing else is ever left out. `BackupTask` adds such a store to the excludes (`store_excludes()`).
- `email_admin` is normalised to `""` when absent or equal to `email_report`.
- `email_errors()` checks `email_when`, `email_summary_day` and `email_summary_time`; `summary_time()` reads the time, also as the number YAML makes of an unquoted `8:30` (minutes in base 60).

Raises `FileNotFoundError` or `KeyError` on validation failure — the web config editor runs the same checks before saving and surfaces them as flash messages.

## `BackupTask` — `backup_task.py`

`BackupTask(task, dir_local, dir_remote).start()` runs the three-step workflow for a single task and returns a status dictionary.

### Step execution

Each step is run via `subprocess.run` (injectable via the `runner` parameter for tests). Steps run in order; if one fails the subsequent steps are skipped.

| Step | Script | Key rsync flags |
|------|--------|----------------|
| Backup | `backup.sh` | `-az --delete --delete-excluded --numeric-ids --exclude-from=excludes.lst --link-dest=<newest snapshot> -e "ssh -o BatchMode=yes -o ConnectTimeout=10 -F '<ssh_config>'"` |
| Retention | `delete_old_backups.sh` | None: it removes what [`retention.py`](#the-rules-of-the-retention-retentionpy) does not keep |
| Sync | `sync_backup_to_remote.sh` | Per snapshot: `-azh --numeric-ids --delete --link-dest=../<previous snapshot> -e "ssh -o BatchMode=yes -o ConnectTimeout=10 -F '<ssh_config>'"` |
| Space | `space.count_task()`, in Python | None: it reads the task folder |

`<ssh_config>` is the SSH client config the web UI manages, `SSH_CONFIG_PATH` in the Flask config (`<DATA_ROOT>/ssh/ssh_config`). `BackupTask` passes it to the scripts in the `MNEMOSYNCE_SSH_CONFIG` environment variable; the scripts fall back to `/data/ssh/ssh_config` only when run by hand. The path is quoted inside the `-e` command, because rsync splits that command on spaces. The app writes the file to a temporary name and renames it into place, so a backup never reads a half-written config. Its text comes from `config.key_hosts.ssh_config()`: a `Host` block per host with the keys tied to it in `<DATA_ROOT>/ssh/key_hosts.json` (the mounted keys first for the host of the `remote-store` key), then `Host *` with the settings and the keys tied to no host, which are offered to every host. OpenSSH adds the `IdentityFile` lines of every matching block in order and skips a file it already has, so a host is offered its own keys first and never another host's.

Every `ssh` of the engine, in Python (`SSH_OPTIONS` of `shell.py`) and in the scripts (`SSH_OPTIONS`), runs with `BatchMode=yes`, so it fails instead of asking for a password, and `ConnectTimeout=10` (`SSH_CONNECT_TIMEOUT`), so a host that is off fails after ten seconds instead of the system's TCP timeout. Without an SSH config file the scripts still pass both.

### Reaching a remote host

Before the backup of a remote source, and before the sync to a remote store, `_host_reachable` logs in over SSH (`ssh … user@host exit`), then checks the folder with `test -d`, and for the store creates it with `mkdir -p`. SSH decides: there is no ping first, so a host that drops ping, such as Windows with its default firewall, costs no wait. Only when the login fails does `_unreachable_message` ping the host (`ping -c 1 -W 3`), to say which case it is: *no answer to ping and no SSH connection* (off, or not on the network) or *answers ping, but SSH failed*, each with SSH's own error. That message is logged and becomes the `skip_reason` of the step that did not run.

Before that, `why_not_used()` of `remote.py` refuses a location that starts with a dash, or whose host does, such as `-x@pc:/folder`: `ssh` and rsync could read it as an option. Its message becomes the `skip_reason` too: of the backup for a source, so the task stops, and of the sync alone for the remote store. `Restore` and `Check` ask it first as well. The configuration stays valid with such a location; it is refused where it would be used.

### Whether a store is the one used before — `store_marker.py`

A store on a drive that is not mounted is an empty folder, or none, and the engine would make it and write to the system drive. `open_store(log_db, which, store, shell)` looks first. It runs a small POSIX `sh` script on the machine of the store, over SSH for a remote one, that says whether the marker `.mnemosynce-store` is there, or else whether there are snapshots:

| The store has | And the database | Then |
|---|---|---|
| The marker | | It is used |
| No marker | Knows that it had one (`store_marker.marked`) | It is refused, also with snapshots: under a mount point can be what an earlier version wrote there unnoticed |
| No marker, but snapshots | Does not know of a marker | It is from before there was one: it gets the marker |
| No marker and no snapshots | Has a successful backup or sync to that path in `task_run` | It is refused |
| No marker and no snapshots | Has none | It is new: it is made, with the marker |
| No marker | Has it `accepted`, on the dashboard | It gets the marker |

`main()` opens the local store for each task, before it makes the task's folder there. When it is refused, `BackupTask.refuse(reason)` gives the status of a run that did not start, with a temporary folder as its working directory, so nothing is written to the store. `BackupTask` opens the remote store in `_open_remote_store`, once the host is reached and before the folder is made; when it is refused, the sync is recorded as not run, with the reason. A store that cannot be looked at counts as refused for that run, without a warning on the dashboard. A marker that cannot be written, as the user may only write in the task folders, is logged, and the backup goes on.

The file is in the store's own folder, not in a task's, so the sync neither sends nor deletes it.

### Snapshots

`backup.sh` makes a dated folder only from a backup that completed, so a dated folder is always a complete snapshot:

1. It removes what a stopped backup left in the task folder: a `.in-progress-<date>` folder, and a `.replaced-<date>` folder whose date exists. A `.replaced-<date>` whose date is missing gets its name back, as it is the complete snapshot of that day (see step 6).
2. rsync writes the backup to `.in-progress-<today>`, with `--link-dest` to the newest dated snapshot, today's included: an unchanged file becomes a hard link to it, and a file whose content, permissions or owner changed is a new file, so the earlier snapshots keep theirs.
3. When rsync ends with exit code 24, files were deleted after rsync listed them, as happens in a source that is in use. The backup goes on: the log names them, and their number goes to the application log. A source that cannot be read any more, such as a drive that fails, gives code 23, which is a failure.
4. When rsync fails, or the backup is [stopped](#stopping-a-run-stoppy), `.in-progress-<today>` is removed, and the snapshots are as they were.
5. When it completed without a file, while the newest snapshot has files, `backup.sh` ends with exit code 3 (`EMPTY_SOURCE`), and `.in-progress-<today>` is removed: see [below](#a-source-without-files).
6. Otherwise `.in-progress-<today>` is renamed to `<today>`. A snapshot made earlier that day is first renamed to `.replaced-<today>`, and removed once the new one has the name. A directory cannot be renamed over a non-empty one, hence the two steps. The day then goes out of `synced_remote.lst`, as the remote has the earlier version: when this backup is not sent the same day, the next sync still sends it.

`delete_old_backups.sh` renames a snapshot to `.in-progress-<date>` before it removes it, so a removal that a restart cut short leaves nothing that looks like a snapshot, and step 1 of the next backup removes the rest. `discard()`, in both scripts, removes a folder also when a folder in it has no write permission, for a Mnemosynce that does not run as root.

Only dated folders (`YYYY-MM-DD`) are snapshots: retention lists only those, the sync sends only those and excludes the others from the task folder it mirrors; it uses `.in-progress-` and `.replaced-` folders of its own on the remote in the same way (see [Remote sync](#remote-sync)). A lock file in `/tmp` keeps two backups of one task from running at once.

### A source without files

A source on a drive that is not mounted is an empty folder. `backup.sh` looks at what rsync made of it, not at the source, so a local and a remote source go the same way, and the task's excludes count. `holds_files()` finds the first entry that is not a folder; folders alone can be mount points. It leaves out the dump of the task's [dump settings](#dump-settings), whose path in the source is in `MNEMOSYNCE_DUMP`, as the dump is also written under a mount point.

On exit code 3 `BackupTask._why_no_backup` gives the reason, which becomes the step's `skip_reason`, and writes the task and its source to the table `empty_source` with `LogDB.miss_source()`. The dashboard warns from there, and `accept_source()` accepts the source: the next backup gets `MNEMOSYNCE_EMPTY_SOURCE=accept`, which skips the check. A backup that succeeds removes the row, so a source is accepted once. The row is for the task with that source: with another `dir_source` it does not count.

### Before the backup

A task's optional `before_backup` is a shell command for making a consistent copy of data that changes while it is copied, such as a database dump, dump settings from which `dumps.py` writes one, or a list of these (see below). `_backup()` passes `_run_before_backup` to `_run_step` as `before`, so it runs inside the backup step, after `step_start` and inside the step's timing:

- For a remote source the command runs as `ssh -F <ssh_config> -o BatchMode=yes -o ConnectTimeout=10 user@host <command>`; for a local source as `sh -c <command>`. It gets the same environment as the step scripts.
- It may run `before_backup_timeout` seconds (default `DEFAULT_BEFORE_BACKUP_TIMEOUT`, 3600).
- When it exits non-zero, times out or cannot be started, `backup.sh` does not run: the backup step is recorded as failed (not skipped) and retention and sync are skipped.
- `<task>_before_backup.log` in the work directory gets the outcome and the last 20,000 characters of stderr and of stdout, so a command that writes the dump to stdout cannot fill it. It becomes the step's `file_log`, which the report email attaches on failure. A command written by hand is written neither there nor to the application log, as it may contain a password; a command written from dump settings is written to both, as `command: …` in the log.

`config_file.before_backup_errors()` validates both keys; the engine does not run a task with an invalid one, and the config editor shows the same errors.

#### Dump settings

`before_backup` may be a mapping with one database of `dumps.DATABASES` and its names, such as `{"postgres": {"container": "app-db", "database": "app"}}`. `BackupTask` runs `dump_command(task)` for it and adds `dump_excludes(task)` to the task's excludes; from then on it runs as a command.

- `dump_errors(task)` checks the settings, for `before_backup_errors()`: one known database, its required and no unknown settings, names of `[A-Za-z0-9_][A-Za-z0-9_.-]*`, an absolute `file` without quotes, a `to` within the source, and an SQLite copy that would not land on the database itself.
- `dump_path(task)` is where the dump goes, on the machine of the source: the folder of `dir_source` (`source_dir()`, without `user@host:`), with `to` or the default name of the database. `dump_command(task)` writes the recipe's command for a POSIX shell, every name and path quoted with `shlex.quote`: the dump to `<path>.tmp`, then `mv` to the path, after `mkdir -p` when the folder is not the source's. For SQLite it first looks with `test -s` whether the database is there, as SQLite would make an empty one and copy that; then it is `sqlite3 … ".backup '<tmp>'"`, or Python's `sqlite3` when `command -v sqlite3` finds none.
- `dump_excludes(task)` gives, for an SQLite file within the source, `/<relative path>` and its `-wal` and `-shm`, with rsync's wildcard characters escaped.

The config editor shows the command of each database with valid settings (`_dump_commands()`). `tests/test_dump_settings.py` checks the settings, the commands and SQLite for real; `tests/test_dump_settings_databases.py` runs the commands against the official images of the other databases and restores their dumps.

#### More than one

`before_backup` may also be a list of commands and dump settings. `each_before(task)` gives the task once for each, with that one as its `before_backup`, so everything above works on one at a time; a value that is not a list gives the task itself.

- `_run_before_backup()` runs them in order and stops at the first that fails, or when the run is asked to stop. Each gets what the ones before it left of `before_backup_timeout`. `<task>_before_backup.log` has a part for each that ran.
- `dump_name()` names one, such as `postgres shop`, or `a command` for one written by hand, which is not shown. The step's reason is then `before_backup number 2 (postgres shop) on <host> failed: …`; without a list it is `The before_backup command on <host> failed: …`, as before.
- `list_errors(task)` refuses a dump that would go where another one goes, also under the `.tmp` name it has while it is made, or over the SQLite file of another. The messages about one of a list have its number (`before_name()`).
- `MNEMOSYNCE_DUMP` has the paths of all dumps in the source, a line each, so none of them counts as a file of the source in `holds_files`.

`tests/test_several_dumps.py` covers these, and `tests/test_functional.py` runs a list over SSH.

### Looking in a source — `look_in_source.py` {#look-in-source}

What looks in the source of a task, on this machine or over SSH, does so with this module. It only reads, and does not know what is looked for:

- `list_source()` has `rsync -r --list-only` list the source, with the excludes of the task. So rsync itself decides what is in the backup, and it does not follow links. `rules(signs, names)` keeps the list short: `DEPTH` folders deep, and only the files that were asked for.
- `ask()` runs one `sh` script on the machine of the source. `script(beginnings, after)` makes it: it says which of the files begin with one of the texts, then runs what the caller adds.

A look takes at most `TIME_LIMIT` seconds, of which `FOR_SCRIPT` are kept for the script. The list that came by then counts. `StopSignal.run()` runs both, so a look can be stopped.

### One look for everything — `look.py` {#look}

`look.look(task, stores, ssh_config, stop)` looks in the source of a task for everything at once, with one list and one login: the databases and apps of [`recognise.py`](#recognise) and the large [virtual disks](#large-files). It gives a `Look`: what it `found`, the `disks`, whether it was `in_time`, what it could not read (`unread`), what Docker said, or the `error` why it could not look at all. The task form shows it. The modules it asks for say what to list and which first bytes to read, and judge what was seen; they do not look themselves.

### Looking for databases and apps {#recognise}

`recognise.databases(listing, answer, task)` says which databases and apps, whose files cannot just be copied, are in what the look saw.

1. **The list** has the files in `SIGNS` and `SQLITE_NAMES`, without what the backup of the task leaves out: the excludes are from `task_excludes()` of `excludes.py`, as for the backup.
2. **The machine.** The script reads the first 15 bytes of the files whose names fit an SQLite database, and `DOCKER` asks `docker inspect` for the containers that run. Its format prints of a container's settings only those named in `_SETTINGS`, so a password does not leave the machine. A container is that of a folder when its image fits, the closest mount first, or when it is the only one with exactly that folder.
3. **What it is.** `KINDS` has the files that say that a kind is there. A folder that may not be read is known by the container that keeps its data there. A database that belongs to an app is in the `parts` of the app. What the task makes a dump of already is left out: by its dump settings, or by a command that names the container or the file.

`proposals.propose(look, task)` says what to do about each: a `Proposal` with what goes `before` the backup, the `excludes`, what is `missing`, and a `note` for why not or what to know. It has the commands and patterns of the recipes for the apps (`COMMANDS`, `LEAVE_OUT`); `tests/test_proposals.py` compares them with the guide, so change both. Each dump gets a name that no other dump of the task has.

To add a database or an app, give it a line in `KINDS` and one in `LAYOUTS` of `tests/test_recognise.py`, from the files it really writes, a recipe in `RECIPES`, and a name in `web/found_in_source.py`.

### Large files that keep changing — `large_files.py` {#large-files}

A snapshot keeps a file that changed again as a whole. `large_files.Changes` finds the large ones that do so again and again. It sees every file of the snapshots while [the space](#counting-the-space-spacepy) is counted, by `on_file` of `count_task()`, so no snapshot is read an extra time. A file is one when it takes `LARGE` (1 GB) or more on the disk, is in the newest snapshot, and is another file on the disk than in the snapshot before in at least half of the last `LAST` (7) snapshots that have it, and at least twice. The table `changing_file` keeps them per task, written with the count; `LogDB.changing_files(task)` gives them, with what their copies take together.

`virtual_disks.py` has the ones to expect in a source without snapshots: files of 1 GB or more with the name of a virtual disk that also begin as one. That size is the length of the file, from the list of rsync.

`large_file_choices.py` says which of them are a question for the task form. Not one that the task keeps by `keep_large_files`, that it makes as a dump, or that is part of a database, which `recognise.is_of_database()` sees from the files around it in the newest snapshot. For what the task leaves out, rsync itself lists these files in that snapshot with the excludes of the task. `to_leave_out(path)` is the pattern for one file.

### Remote sync

`sync_backup_to_remote.sh` mirrors the task folder to `<dir_backup_remote>/<task>/` in separate rsync runs, so memory use on both ends depends on the size of one snapshot, not on the number of snapshots:

1. The task folder without its snapshots (logs, `excludes.lst`) and without `pins.json`. Snapshot folders, and `.in-progress-` and `.replaced-` folders, are excluded and therefore protected from `--delete`.
2. What a stopped sync left on the remote is removed: a `.in-progress-<date>` folder, and a `.replaced-<date>` folder whose date exists. A `.replaced-<date>` whose date is missing gets its name back, as it is the complete snapshot of that day (see step 4).
3. The [pins](#pinned-snapshots-pinspy), merged with those on the remote. When that fails, the sync stops.
4. Each snapshot, oldest first, is sent to `.in-progress-<date>` on the remote, with `--link-dest` to the version of that snapshot already there (after a second backup on a day) and to the snapshot before it: unchanged files become hard links there, as they are locally. Only when rsync completed is it renamed to the date; a version that was there steps aside as `.replaced-<date>` and is removed once the new one has the name. `--hard-links` is not used, because it makes rsync track every file of every snapshot. The link base is always the last snapshot known to be complete on the remote; a snapshot whose transfer failed is never used. A snapshot listed in `synced_remote.lst` in the task folder and present on the remote is skipped, except the newest, which a second run on the same day can change. The first line of `synced_remote.lst` names the destination it was written for; after a change of destination the list is ignored and every snapshot is sent.
5. Remote snapshots that no longer exist locally are deleted when they are listed in `synced_remote.lst`, so this local store sent them and its retention removed them, and only when every snapshot synced successfully. One that was not deleted stays on the list for the next sync. Any other is left, and named in the step's log: a local store without the list is new, or an empty folder because its drive is not mounted, and the remote may have the only copy. For the same reason the list itself is not sent, and a copy on the remote, from before v1.2.2, is removed. A snapshot is renamed to `.in-progress-<date>` before it is deleted, so what is left of a deletion that was cut short does not look like a snapshot, and step 2 of the next sync removes it.

The clean-up, the renames and the deletions are POSIX `sh` scripts that run in the task folder on the remote: over `ssh -F <ssh_config> -o BatchMode=yes -o ConnectTimeout=10 user@host`, with their arguments quoted for the remote login shell, or in a local `sh` for a local destination. `discard()` in them removes a folder also when a folder in it has no write permission, which `rm` alone cannot for a user who is not root; it changes the permissions of folders only, as files are shared with other snapshots. They need nothing on the remote store that the engine did not use already: it checks and creates the remote folder over SSH with `test -d` and `mkdir -p` before the sync.

`main` gives each `BackupTask` its `bandwidth_limit`, from `config_file.sync_bandwidth_limit(config, task)`: the task's `sync_bandwidth_limit`, else the one at the top, None for none or `0`. `BackupTask` passes it to the scripts as `MNEMOSYNCE_SYNC_BWLIMIT`, and the sync script adds `--bwlimit=<limit>` to every rsync that sends to the remote store (not to `--list-only`); without it, none. `config_file.bandwidth_limit_bytes()` is what `ConfigFile` and the config editor check with: rsync's units, a number without one refused (rsync would read it as KiB), at least 512 bytes, or 0.

`BackupTask` passes the step log path it records as `LOG_FILE`, so the report email attaches the script's own log when the step fails; without it the script writes `<task folder>/<task>_sync_remote.log`.

#### Progress file

When `BackupTask` gets a `progress_file` (the web app passes one), the scripts get `MNEMOSYNCE_PROGRESS_FILE` and `MNEMOSYNCE_TASK` in their environment. The sync script then writes its progress to that file as `key=value` lines: `task`, `snapshots_total` (the snapshots this run sends, counted before the first), `snapshots_done` (sent completely), `snapshots_failed`, `snapshot` (the one being sent, empty in between), `files` and `bytes` sent of it so far, `speed` (bytes per second, as rsync last measured it) and `bwlimit` (the limit, as in the configuration, or empty). It writes a temporary file and renames it, so a reader never sees half of one. A file it cannot write does not stop the sync; the first failure is noted in the sync log.

The files, bytes and speed come from rsync's `--info=progress2 --no-human-readable --outbuf=N` output, read in a pipe and written at most once a second. That option only adds one summary line per update: it does not make rsync scan the whole snapshot first, as `--no-inc-recursive` would. `pipefail` keeps rsync's exit status as the snapshot's result. Without the variable the script runs rsync as before.

#### Progress events

The engine logs a `progress` dict with the records the web app's progress view follows (see [Running](web-app.md#running-runspy)): `task_start` and `task_end` from `main()`, and `step_start`, `step_end` and `step_skipped` from `BackupTask`, each with the task name.

### One run per task

`BackupTask.start()` holds an exclusive file lock for the whole run (backup, retention and sync), in the temporary directory and named after the task folder (`task_lock_path(work_dir)`, taken with `hold_task_lock(work_dir)`, both in `task_lock.py`). A second run of the same task, for example from the command line while the web app runs it, stops at once with every step skipped and "Another run of task '<name>' is in progress" as the reason. Within the web app runs are already one at a time; the lock covers other processes. A [restore](#restoring-restorepy) of the task holds the same lock.

`backup.sh` has a lock of its own, for when it is run by hand: `/tmp/mnemosynce-backup-<key>.lock`, where the key comes from the real path of the task's folder in the local store. Two installations with a task of the same name, each with its own store, so do not wait for each other. The locks are not in the store itself, as a network drive may not support them.

## Looking in the remote store — `remote_snapshots.py` {#remote-snapshots}

`snapshots(store, task)` gives the snapshots of a task there, newest first, with their pins, and `folder(store, task, snapshot, path)` what is in a folder, as `snapshot_entries.Entry`, which the local store has too. Both only read, and connect only when they are called. Each runs one script with `shell.run_script()`, over SSH or in a folder on this server, in which rsync lists the folder; the sync needs both there already.

**A path never leads outside its snapshot.** `split_path()` refuses `..` and the like before anything is sent. The script then goes into the folder and compares where it is with where it should be: a link on the way makes that another place, and it lists nothing. It lists the folder it is in, not a path, so nothing can be put in its place in between. Raise `NotInSnapshot` for all of these, so an answer does not tell what is there.

**A look ends**, after `TIME_LIMIT` seconds or when its `StopSignal` says so. Everything a script prints ends with `end`, so a connection that drops halfway is not taken for a short list. `CannotLook` says why there is no answer.

### Downloading from it — `remote_download.py` {#remote-download}

`Download(store, task, snapshot, path)` starts one script there and waits, `TIME_LIMIT` seconds at most, for the line that says what comes: a file with its size, or a folder. It keeps to the snapshot as a look does. `contents()` then gives a file as `cat` sends it, and `members()` a folder as `tar` does, one `Member` after the other, so nothing is kept on either side. `close()` ends it, there too.

**What comes to an end is whole.** Of a file, as many bytes come as were promised. The script puts a line after the archive of a folder: without that line, and the end of the archive before it, `CannotLook` is raised. It is too when nothing comes for `STALL_LIMIT` seconds.

**What is not sent** is in `not_sent()` once all came, from what `tar` said, such as a file that the login may not read. A second name of a file (a hard link) comes as a file from GNU tar, and as a `Member` of the kind `same` from BusyBox, which cannot do otherwise.

## Restoring — `restore.py`

`Restore` puts a file or folder of a snapshot back in the task's source. `target_of(dir_source, path)` gives where: the SSH login (`user@host`, or None for a local source) and the same path below the source's folder, as the backup copies `dir_source/` into the snapshot. `Restore.run()` never raises; it logs `step_start` and `step_end` with step `restore` (see [Progress events](#progress-events)) and returns a status with `success`, `message` (why it failed, or what it did), `files`, `bytes`, `written`, `aside`, `dt_start` and `dt_end`.

1. `CHECK_SCRIPT`, a POSIX `sh` script, runs on the machine of the source, through `ssh … sh -s -- <path>` for a remote source and `sh -s` for a local one, so both go the same way. It prints what is at the target (`kind`: `none`, `file`, `dir` or `link`), the nearest folder that exists on the way to it, and whether that folder, and a folder at the target, can be written (`test -w`, false on a read-only mount too). When not, the restore stops with nothing changed; for a local source, `os.statvfs` tells a read-only mount apart. Replacing a folder by a file, or the other way round, is refused too.
2. `count(place)` counts the files and their size in the snapshot, for the progress; the restore page calls it with a time budget.
3. `PREPARE_SCRIPT` moves the current version aside to `aside_name(target, now)`, `<target>.before-restore-<date>-<time>`, when it is kept and there is one, and refuses if that name exists; then it makes the folders on the way with `mkdir -p`.
4. `rsync -a --numeric-ids -ii --out-format='%i %l %n'`, without `--delete`, from the snapshot to the target, over `-e` with the backup's SSH options and config (`rsync_ssh_command()`, quoted as `backup.sh` quotes it). `-ii` lists every item, also those that are the same already, so `_item()` reads each line into its kind, whether it was written, its size and name, and `on_progress` gets the files and bytes done. When rsync fails, the message says after how many files, at which path, and rsync's error.

`refuse(reason)` gives the status of a restore that does not start, logged the same way.

### From the remote store — `remote_restore.py` {#remote-restore}

rsync does not copy from one machine to another, so `RemoteRestore`, a `Restore` that takes the remote store in place of a file on disk, has two steps, each with its [progress events](#progress-events) and its own count: `fetch` gets everything to a folder on this server, and `restore` is `Restore` as above, from there. `Restore.steps` names the steps, and `step` the one it is at.

1. `remote_snapshots.measure()` tells whether it is a file or a folder, and how many files of what size there are, with a dry run of rsync there. It keeps to the snapshot as a look does. `COUNT_LIMIT` is how long that may take; a page gives it less, and with `must_count=False` a folder that takes too long is not an error.
2. The check of the source comes next, so nothing is fetched for a source that cannot be written. `Restore` does it again once everything is there.
3. `room_needed()`, the size and a block of the disk for every file, is compared with `room_free()`. With too little nothing is fetched.
4. rsync fetches to `.in-progress-restore` (`FETCHED`). The path goes in a list, `--files-from=-`, as rsync takes a `*` in an argument for a pattern. Any exit code but 0 ends the restore, also when only one file could not be read. The source has not been touched until then.

**Where it fetches to** is for the caller, who asks `fetch_in()`: the folder of the task in the local store, or the data folder when the store cannot be used. The folder is removed at the end, however that went. What a restart left behind goes with the next restore to that place; in the local store also with the next backup, by its name, and in the data folder when the web app starts. The sync leaves that name out.

**A store that is a folder on this server** is put back from directly, without fetching.

**`stop()`** ends the count or rsync, from another thread, and the status then has `stopped`. Once `restore` starts it returns False and the restore finishes, as the source would otherwise be left halfway.

## An export — `export_file.py` {#export-file}

An export is one encrypted file with what a new server needs. `collect()` reads it: `backup_config.yml`, `config_history/`, the keys in the SSH folder with `key_hosts.json` and `known_hosts`, and `log.db` through SQLite's backup, so it is consistent while a run writes, with `manifest.json` saying what it holds. It takes files by their names, so anything else in the data folder is not in it.

`make_key()` derives a key from a password with scrypt (N=2^17, r=8, p=1). `encrypt()` writes `MNEMOSYNCE-EXPORT\n`, a JSON header (format, version, scrypt parameters, salt, nonce) and the gzipped tar encrypted with AES-256-GCM, with the header as associated data. `decrypt()` refuses a file that is not an export, a newer format or version, and a wrong password or damaged file, which GCM cannot tell apart; it bounds the scrypt parameters of the header. `unpack()` reads only the member names in `_MEMBER_RE`. The web UI [puts it in place](web-app.md).

## The copy of the settings — `settings_copy.py` {#settings-copy}

An export on the remote store, that is kept up to date by itself. `choose()` makes a key of a recovery password; after that `make()` needs no password. It runs after each run (`main.py`, so also from the command line) and after a change of the configuration in the web UI (`web/settings_copy.py`, in a thread of its own).

**The password is not kept.** `settings_copy.json` in the data folder, `0600`, has the key with its salt, the name of the file, and how the last copy went. It is not in an export. Who can read that file can open the copy, but can read the SSH keys next to it as well.

**The copy arrives whole or not at all.** Three connections, with the login and the bandwidth limit of the sync:

1. `_LOOK` looks for the [marker](#whether-a-store-is-the-one-used-before-store_markerpy) of the store. Without it nothing is sent: the first sync makes it.
2. rsync sends the file as `.<name>.part`. It writes in place, so what a broken connection leaves behind has one name, and the next copy writes over it.
3. `_PUT` compares the size, makes the copy that is there the previous one, and gives the new one its name.

The file is `mnemosynce-<server>-<number>.export`, next to the folders of the tasks, and the one before it `….previous.export`. The random number keeps two servers of the same name apart. The host name of a container says nothing (`server_name()`), so the caller of `choose()` gives a name.

**After a new password** `replaces` stays true until a copy with it arrived. That one does not keep the copy before it, as it opens with the old password.

**One at a time**: two lock files in the data folder keep the web UI and a run from the command line apart, one for sending and one for `settings_copy.json`. A password that is chosen while a copy is being sent is not lost.

## Checking a snapshot — `check.py`

`Check` compares a snapshot of the local store with another copy by checksum, and writes nothing: `rsync -rlDt --checksum --dry-run --delete -ii --out-format='%i %l %n'`. With `against` `REMOTE` the snapshot is the sender and `remote_task_dir(dir_remote, task)/<snapshot>/` the receiver, over `-e` with the backup's SSH options and config when the remote store is `user@host:/path`; with `SOURCE` the source is the sender and the snapshot the receiver, with the task's `excludes.lst`. `-rlDt` without `-p`, `-o` or `-g`: rights and owners are not compared, and with `--checksum` a time alone does not make a difference either.

Every line rsync itemizes is a difference; `_item()` reads it, and `_kind()` names it from its flags. Against the remote store `>f+++` is `missing`, `*deleting` `extra`, and any other change `different`: all faults (`FAULTS`). Against the source the sender is the newer side: `>f+++` is `added`, `*deleting` `removed`, a file whose size and time match but whose checksum does not (`>fc` without `s` or `t`) `damaged`, the one fault, and any other change `changed`. A file that cannot be read on either side has no checksum to match, so it differs. The `f` lines of the sender are the files and bytes read, given to `on_progress`; `count()` of `restore.py` counts the snapshot first, for the total.

`run()` never raises; it logs `step_start` and `step_end` with step `check` and returns a status with `success` (completed without a fault), `completed`, `stopped`, `files`, `bytes`, `faults`, `changed`, `differences` (`[{path, kind}]`, faults first, at most `MAX_LISTED`, 1,000), `more` (those not listed) and `message`. A snapshot that is missing, or that `synced(task_dir, dir_remote, task)` does not list for a check against the remote store, is refused (`refuse(reason)`): `synced_remote.lst` in the task folder, which the sync script writes, names the destination on its first line and then the snapshots sent completely. rsync exit `0` and `24` (files vanished) complete the check; another code does not, and the message gives rsync's last error. `stop()` terminates rsync, from another thread.

`check_report.py` writes the email of checks: `needs_email(status)` for a fault, or for a monthly check that did not complete (never for a stopped one), `subject()`, the notification `notice()`, and `compose()` with `check_template.html` and `.txt`, the first `LISTED_IN_EMAIL` (50) differences of each. `describe_checks()` gives the lines the report after a run and the weekly summary list.

### Error handling

A step succeeds when its script ends with exit code 0, and fails otherwise; what the script said on stderr gives the reason, see [why a step failed](#why-a-step-failed).

An error that no step expects, such as a setting of the task that cannot be used, or a bug, ends only that task. `ended_by_error(status, exc)` makes a failed run of what there is: the steps that ended keep their result, the step it was on gets the error as its reason, and those after it did not run. `BackupTask.start()` calls it for an error in the run, and `main()` for one before the task could start; the run is stored and told as any other, the tasks after it run, and the whole traceback goes to the log. Output of a command that is not in the encoding of the machine is no error: what cannot be read of it is replaced. An email report that cannot be made, such as on a full disk, does not hold back the notification.

### Trying a restore — `trial.py` {#trial}

`Trial.run()` fetches a few files of a task from the remote store and compares them with the snapshot here. As every `TrialRun` (`trial_run.py`) it never raises, and returns a status as a check does, with `nothing` for a task that has nothing to try yet, which is a success. It takes the lock of the task itself, so the caller must not hold it.

1. The newest snapshot on the remote store that is also here and in `synced_remote.lst`. One that was made again here and not sent yet is passed over: a difference would be no fault.
2. `_choose()` picks from the snapshot **here**, so a file that is gone there is found. Every file that is not too large has the same chance to be one of 500; of those, in random order, it takes what fits in `MAX_FILES` and `MAX_BYTES`.
3. rsync fetches them to the folder a [restore](#remote-restore) uses, which is tidied up the same way. From a store on this server it copies too, unlike a restore, as reading the file is what is tried. Exit code 23 means that some files did not come: the others are compared.
4. Each file is compared byte by byte. For one that did not come, `remote_snapshots.present()` tells `missing` from `unreadable`.

5. The SQLite databases are tried after that, each time all of them, see below.

A trial is not given the source of the task, so it cannot write there.

**The databases** are found in the same walk that picks the files, and are not among the files picked. `sqlite_trial.database_of()` takes a file for one when it is a copy the task makes (`copies`, from `dumps.sqlite_copies()`), or when it has such a name and begins as one (`recognise.has_sqlite_name()` and `begins_as_sqlite()`, which the look in a source uses too). Its `-wal` and `-journal` files are parts of it.

- The copies of the task go first, and then the smallest. What fits in `MAX_DATABASES` is fetched with one rsync and compared like the files. One that differs, or did not come whole, is not opened.
- A database that is too large for what is left is copied from the snapshot here with `cp`, one at a time, and has `here`. Without room for a database, that one is `untried` and the others go on.
- `sqlite_trial.look()` opens the copy and runs `integrity_check`. Only the errors `SQLITE_CORRUPT` and `SQLITE_NOTADB`, and what the check finds, are damage. Any other error, such as a collation or function of the app, is `CannotTry`, which is no failure. SQLite asks every few thousand steps whether the trial was stopped.
- A journal can name a file of another database, for a write to several at once. SQLite would look for that file where the app has it, and can remove it, so such a copy is not opened.

`status["databases"]` has each with its `state` and a `message` of its own, which says what to do; `differences` holds the files only, and `faults` counts both.

**The copy of the settings** has a trial of its own, `SettingsTrial` in `settings_trial.py`, as there is one per server and not per task. It fetches [the copy](#settings-copy) and opens it with the key in `settings_copy.json`: the key was made from the recovery password, so that opens it too. It says how many tasks, SSH keys and runs are in it, and uses nothing of it. A copy that is missing, does not open or has no task in it is a fault. Without a copy there is `nothing` to try, also when the remote store or the recovery password changed after the last one. It holds the lock for sending while it fetches, so no copy with a new key comes in between.

`trial_report.py` tells how a trial went, as `check_report.py` does for a check: `subject()`, the notification `notice()` with event `trial`, `compose()` with `trial_template.html` and `.txt`, and `describe_trials()` for the report after a run and the weekly summary, which share `_trials.html` and `_trials.txt`. When it is told at once is up to `check_report.needs_email()`, for both.

### Counting the space — `space.py`

The step `space` (`SPACE_STEP`) runs after the sync, also when retention or the sync failed, whenever the backup made a snapshot; otherwise it is skipped with *No new snapshot to count*. `status["success"]` is settled before it, so the count never changes whether the task succeeded, and `email_report.run_failed()` ignores it. When the task folder cannot be read the step fails and its log, `<task>_space.log`, says why; the result goes into `status["space"]` only when it succeeded.

`count_task(task_dir)` walks the folder with `os.scandir` and `lstat`, never following a link, and counts sizes as `du` does, in blocks (`st_blocks * 512`):

- `used`: every inode once, over the whole task folder; a set of `(st_dev, st_ino)` keeps the inodes with more than one link that were counted.
- per snapshot, in date order: `added`, what no earlier snapshot held; `full_copy`, every path counted; `freed`, the inodes whose every link is in that snapshot (a directory, or a file whose `st_nlink` equals the links found in the snapshot). A file linked from anywhere else, another task included, is not freed: it would stay on the disk.
- `store_size` and `store_free`, from `os.statvfs` of the task folder.

When the sync step of the run succeeded, `BackupTask._count_remote()` counts the task's folder on the remote store too, into `status["space_remote"]`. For `user@host:/dir` it runs `ssh … user@host sh -s -- <dir>/<task>` with `space.REMOTE_SCRIPT` on stdin: a POSIX `sh` script that prints one line per figure, in kB (`df <size> <free>`, `used <kb>`, `added <snapshot> <kb>` from one `du -sk` over every snapshot, `full <snapshot> <kb>` from `du -skl`, and `freed <snapshot> <kb>`, the directories and the files with one link from `find … -exec ls -skd`), or `error <figure> <reason>` for one it could not count, and always exits 0. `parse_remote(output, dt_counted)` turns that into the shape of `TaskSpace.as_dict()`, with None for a figure not counted, plus `errors`, a sentence per figure. A failed `ssh` adds its last stderr line as an error. A remote store on a local path is counted with `count_task`. `_count_remote()` never raises: the remote count never fails the step. A test runs the script with `sh` against the same tree as `count_task`, and the functional tests run it over SSH against BusyBox.

### The rules of the retention — `retention.py`

Every rule is in this module, for the script that removes and for the pages. It uses the standard library only, as `delete_old_backups.sh` runs it by itself: `python3 -I retention.py <daily> <weekly> <monthly> <yearly>` reads the snapshots there are from stdin and prints those to keep. When that fails, or prints nothing, the script removes nothing.

- `Policy` holds the four numbers, with the defaults. `policy_of(config, task)` takes each from the task's `retention`, else from the one at the top, else the default. It skips a number that cannot be used, so a page shows something; `config_file.retention_errors()` refuses it before a run starts.
- `kept_by(names, policy, today)` names the rules that keep each snapshot. It works from how many periods ago a snapshot is, so a large number costs no time. A snapshot dated after today stays.
- `retention(names, policy, today)` adds `until`, the last day a rule keeps it. A test runs the retention day by day and holds every snapshot to its date. Both pages that list snapshots show it with the macros in `web/_kept.html`.
- `doubtful_dates(names, known)` keeps the script from running when there is more than a year between two of the 7 newest snapshots, as the clock may be wrong. After a retention that succeeded, `remember()` writes the snapshots it left to `kept.lst` in the task's folder, and a gap between two of those (`last_left()`) is no reason: a policy with few snapshots makes such gaps itself. Without the file, as at the first run after an update, every gap counts.

### Pinned snapshots — `pins.py`

`pins.json` in the task's folder has the date of each pinned snapshot with its note. `read()` raises `PinsError` for a file it cannot use, so no caller takes that for "nothing is pinned". `write()` is atomic. After the last pin goes, the file stays as `{}`: the remote store has to hear it. Like `retention.py` it uses the standard library only, for the scripts.

- **Retention**: the script adds `python3 -I pins.py list <folder>` to what `retention.py` keeps. When that fails it removes nothing.
- **Backup**: before the step, `BackupTask._pinned_today()` drops the pins of snapshots that are gone, so a new snapshot of a day is not pinned by the pin of an old one. When the snapshot of today is pinned the step does not run: it is stored as a success with `PINNED_TODAY` as its `skip_reason`, and retention, sync and space go on. When the file cannot be read and there is a snapshot of today, the run stops, as a backup could replace a pinned one. Without one the backup is made and the retention fails.
- **Sync**: `pins.json` is left out of the mirror and sent on its own. `pins.py merge` takes the pins of the local store, and from the ones on the remote store only those of snapshots that the remote store alone has. So a new local store keeps them there, and an unpinned snapshot is unpinned there too.

The web UI writes the file under the task's lock (`hold_task_lock`), which a run holds as well.

### Status dictionary

`start()` returns a dict shaped like:

```python
{
    "name": "ServerData",
    "success": True,
    "dt_task_start": 1714000000.0,
    "dt_task_end":   1714000120.0,
    "steps": [
        {
            "step": "backup",
            "success": True,
            "dt_start": 1714000000.0,
            "dt_end":   1714000060.0,
            "time_elapsed": "00:01:00",
            "dir_from": "/data",
            "dir_to":   "/mnt/backup/local/ServerData/2026-04-19",
            "file_log": Path("ServerData_backup.log"),
        },
        # ... retention, sync, space
    ],
    # When the space step succeeded: space.TaskSpace.as_dict()
    "space": {"used": 1200, "full_copies": 9800, "store_size": ..., "store_free": ...,
              "dt_counted": 1714000120.0,
              "snapshots": [{"name": "2026-04-19", "added": 300, "freed": 200,
                             "full_copy": 4900}, ...]},
    # When the sync succeeded: space.parse_remote(), None for what was not counted
    "space_remote": {"used": 1200, ..., "errors": ["Could not count ...: ..."]},
}
```

## `LogDB` — `database.py`

A thin SQLite wrapper around `log.db`. Its tables, their keys and the columns of `task_run`, which holds the history of the runs, are on the page [Data model](data-model.md); here is what the methods do with them.

`get_tasks_last_success()` gives per task the start of its last whole success: a run in which every step succeeded and that was not interrupted. `last_success_ends()` gives per task the end of that run and the end of its last successful backup step, `first_run_starts()` the start of its first run; the [stale check](web-app.md#backups-that-stopped-stalepy) uses them. The table `stale` keeps per task when it was first watched, when it went late and when it was last emailed about, through `stale_states()` and `set_stale_state()`.

A run is written down when it starts. `main()` passes `LogDB.open_run` to `BackupTask` as `on_change`, which calls it when the run starts, and as each step starts and ends, with the step it is on and the path of its lock file. That goes into `run_open`, one row per run that has not ended; `add_task_run()` stores the run and removes that row in one transaction.

`close_interrupted_runs(is_running)` stores the rows left in `run_open` whose lock no process holds (`task_lock.task_lock_held`) as interrupted runs: the steps that finished, the step it was on with `skip_reason` *Interrupted*, the steps after it as not run, and `interrupted = 1`. A run that stopped while it counted the space did its backup, retention and sync: it is stored as the run it was, with its own success, not interrupted and without a notice, and only its space step is marked *Interrupted*. The web app calls it when it starts; `main()` calls it before a run, and at once when the program is ended during a run. A run from the command line that is still going holds its lock, and is left alone.

The `notice` table holds interrupted runs and scheduled runs that were missed (`kind` `interrupted` or `missed`; see [Missed runs](web-app.md#missed-runs-missed_runspy)). `unreported_notices()` gives those no report mentioned yet; `main()` passes them to the report and calls `mark_reported()` when it was sent. `missed_runs()` gives the missed runs the dashboard warns of: not dismissed, and the task did not start since.

`add_task_run()` also stores `status["space"]`, in the same transaction: a row in `space_count` (per task and count: `used`, `full_copies`, the number of snapshots, `store_size`, `store_free`), kept as history, and the task's rows in `snapshot_space` (per snapshot: `added`, `freed`, `full_copy`), replaced by each count. `last_space()` gives per task its last count, `snapshot_space(task)` its snapshots, newest first, and `store_samples(since)` the file system's size and free space of every count since then, for the pace of the [local store](web-app.md#the-stores-storepy). `status["space_remote"]` goes the same way into `remote_space_count`, which also keeps `errors` as a JSON list, and `remote_snapshot_space`; each of these methods takes `store`, `LOCAL` (the default) or `REMOTE`.

The table `restore_run` holds the [restores](#restoring-restorepy), apart from `task_run`, so a restore does not count as a run of the task: not for the last success, the stale check, the success rate or the reports. `start_restore()` writes one down as it starts, with the task, snapshot, path, target and mode, and returns its id; `end_restore(id, status)` stores the end, the result, the files and bytes and the message. `close_open_restores()` marks a restore without an end as interrupted (`INTERRUPTED_RESTORE`); only the web app restores, one run at a time, so it is called when the web app starts and before each restore.

The table `check_run` holds the [checks of snapshots](#checking-a-snapshot-checkpy), apart from `task_run` as well, with the result, the counts, `differences` as JSON, `monthly` and `dt_reported`. `start_check()` and `end_check(id, status)` write one down; `close_open_checks()` marks one without an end as interrupted (`INTERRUPTED_CHECK`). `last_checks(task)` gives the last check of each snapshot, for the Snapshots page; `unreported_checks()` the checks that ended and no report or summary listed, which `main()` passes to the report, and `checks_between()` those of the summary; both mark them with `mark_checks_reported()` once sent.

The [trials of a restore](#trial) are in the table `trial_run`, which has a class of its own, `TrialLog` in `trial_log.py`: `LogDB.trials`. `start()` and `end(id, status)` write one down, with what only some trials have, such as the files and the databases, as JSON in `result`; `get(id)` and the others give the status back as it was. `latest()` has the last trial per task that ended and nobody stopped, `close_open()`, `unreported()`, `between()` and `mark_reported()` do what those of the checks do. The trial of the settings has the empty text as its task.

`LogDB` is used as a context manager (`with LogDB(...) as db:`). The web dashboard reads the same database via the separate `dashboard_data.py` module.

## `EmailReport` — `email_report.py`

`EmailReport.send_mail(lst_task_status, notices, checks, no_copy, trials)` enriches the raw status dicts, renders HTML and plain-text bodies via Jinja2, says why steps failed (`describe_failures()`), attaches the log files of failed steps as zips, and sends through the `send` it was given (`MailServer.send`, or a fake in tests) to `email_report`, and to `email_admin` when it is in CC. `send_message()` logs a message that could not be sent, with the exception's type, instead of raising, and `send_mail` returns whether the email was sent. `notices`, interrupted and missed runs from `LogDB.unreported_notices()`, get a section *Earlier runs that did not complete*, and their number goes into the subject. `checks`, from `LogDB.unreported_checks()`, get a section *Snapshot checks since the last report*, and `trials` one of their own. `no_copy`, why there is no new copy of the settings, gets one too; the subject still says that the back-up succeeded.

`enrich_task_status()` is a pure function (separated from the class) that:

- Adds `time_task_elapsed`, formatted `dt_task_start`/`dt_task_end`.
- Looks up the last successful run per task from `LogDB` and sets `days_since_last_success`.
- Fills in any steps that were never reached (so templates always see all three steps).

## The language of what is sent — `language.py` and `messages.py` {#language}

What Mnemosynce sends is made without a browser, so its language is a setting, `language`. The texts in the code are the English ones; `backup_server/translations/<language>/LC_MESSAGES/messages.po` has the engine's translations, read as they are. The engine uses nothing of the web UI, so a run from the command line sends in the same language.

- **`of_config(config)`** gives the language of a configuration: English without one. A language that is not [offered](web-app.md#a-new-language) is English too, with a warning in the log; only the editor refuses it (`config_file.language_errors()`), never `ConfigFile.read()`.
- **`with speaking(code):`** makes what is in the block in that language, for this thread. Outside it everything is English, so the log and the database stay so without a thought. Make an email or a notification within the block; it keeps its `language` for what is added to it later (`without_email()`, *… and 3 more*).
- **`_()`, `ngettext()` and `N_()`** are as [in the web UI](web-app.md#languages), and `moment()`, `day()`, `number()` and `size()` write as is usual in the language. A text goes in as a whole sentence, never put together from parts.

**What was written down before** is in English, such as how a check ended or what is wrong with a setting: a run has no reader yet, and an earlier run must show in a language that comes later. `messages.py` holds the texts of these messages, with `%(name)s` for what differs each time. `translated()` finds the text a message was made from, and puts the values into the translation; a message it does not know, such as one of rsync, stays as it is. A new or changed message goes into this file, and the old text stays there as long as a database can hold it. A test in which the engine makes a message that is not in the list fails.

## Push notifications — `notify.py`

`find_notifier(env)` reads the [settings](../user/notifications.md#push-notifications) from a mapping and gives `(Notifier, None)`, `(None, None)` when they are off, or `(None, problem)`. The problem names the setting and never its value: an address can hold a topic or webhook id that is as good as a password. `Notifier.label` has only the service and the host. `*_FILE` is read with `mail_server.read_secret()`; `unreadable_file()` says why it cannot be, apart from it, so a problem that is logged never comes from where a secret is read.

`Notifier.send(note)` posts a `Notification` (`event`, `title`, `lines`, `problem`, and the `language` it is made in) and returns None, or what went wrong in words of its own, without an exception, so nothing of the settings reaches a page or the log. It uses `urllib`, waits ten seconds, and refuses redirects: following one turns the `POST` into a `GET` that succeeds without delivering anything. ntfy gets JSON at the root of the server with the topic in it, as a header cannot hold every character of a task's name; Gotify gets it at `/message`. `Notification.message` cuts the text to ten lines, below the 4096 bytes over which ntfy makes an attachment of it. `notify(env, note)` does both, logs the outcome, by the `event` as the log is in English, and returns whether it was sent.

`main._report()` makes `run_warning.failed_run()` from the statuses when `run_failed()` says so, before the email report adds the steps that did not run to them. When the email could not be sent, the notification says so (`without_email()`), or is about that alone when nothing failed (`email_failed("report")`). The notices are marked as reported when either got through, or when neither is set; the checks only when the email went out or email is off, as the notification does not name them.

## How an email is made — `email_message.py`

`make_message(template, subject, sender, recipients, **values)` makes an email from `<template>_template.txt` and `<template>_template.html`, with HTML escaped only in the HTML part; a second recipient gets a copy. It is in the [language](#language) in use. The weekly summary, the two warnings and the emails of a check and of a trial use it. The report of a run is made in `email_report.py`, as it has attachments, which are next to the text in a `multipart/mixed`. Both make the text with `both_parts()`: plain text first and HTML last, as a mail program shows the last one it can. The logs that are attached stay in English. `trial_email()` is the test email of the General page, and the email about a mistake in the configuration is made by `config_problem.compose()`: both are plain text. Every HTML template extends `_layout.html`, which has the header, the greeting and the footer.

A text in a template goes through `_()`, `ngettext()` or `{% trans %}`, as in the web UI. In a `.txt` template, use the first two at the end of a line: a block tag there takes the line break with it. What each email says is in `tests/emails`, in English and Dutch; after a change of a text, write those files again with `uv run --extra dev python -m tests.test_language_of_emails` and read the difference.

## The weekly summary — `weekly_summary.py`

`summarise(db, tasks, start, end)` collects a summary from `LogDB.runs_between()` and `LogDB.notices_between()`: per task the runs, how many succeeded and the last success, and the runs that went wrong. A run a person stopped is counted apart (`stopped`), and is no problem. A failed run is listed by its first failed step; an interrupted run is stored as a run and as a notice, and listed once, by its notice. The checks of snapshots of the week come from `LogDB.checks_between()`, the trials from `LogDB.trials.between()`. `compose()` renders `summary_template.html` and `.txt`, with HTML escaped only in the HTML part. `send_summary()` sends it to `email_report`. When it is due is up to the web app ([weekly summary](web-app.md#weekly-summary-weekly_summarypy)); `LogDB.last_summary()` and `set_last_summary()` keep when the last one went out, in the table `summary`.

## The warning when backups stopped — `stale_warning.py`

`compose(late, back, sender, recipients)` renders `stale_template.html` and `.txt` for the tasks that are late and the tasks that are back, with HTML escaped only in the HTML part, and `subject()` names them; `notice(late, back)` is the notification. When to send it is up to the web app ([backups that stopped](web-app.md#backups-that-stopped-stalepy)).

## The warning that a store fills up — `store_warning.py`

`compose(which, store, sender, recipients)` renders `store_template.html` and `.txt` for the store `which`, `local` or `remote`: when it will be full and why, from `web.store.store()`, or with `store=None` that it has room again; `notice(which, store)` is the notification. When to send it is up to the web app ([the stores](web-app.md#the-stores-storepy)).

## Shell scripts

The three bash scripts live in `src/backup_server/` alongside the Python modules and are resolved via the module-level `_SCRIPTS_DIR = Path(__file__).parent` constant in `backup_task.py`. They are included in the installed package via the `*.sh` glob in `pyproject.toml`'s `[tool.setuptools.package-data]` section.

| Script | Arguments | Purpose |
|--------|-----------|---------|
| `backup.sh` | `NAME DIR_BACKUP DIR_SOURCE [LOG_FILE]` | rsync snapshot with hard-link deduplication |
| `delete_old_backups.sh` | `NAME DIR_BACKUP [LOG_FILE [DAILY WEEKLY MONTHLY YEARLY]]` | Remove the snapshots that no rule of `retention.py` keeps and that are not [pinned](#pinned-snapshots-pinspy); without the numbers, by the defaults |
| `sync_backup_to_remote.sh` | `NAME DIR_LOCAL DIR_REMOTE [LOG_FILE]` | rsync each snapshot to remote storage, over SSH using the config in `MNEMOSYNCE_SSH_CONFIG` (see [Remote sync](#remote-sync)) |

!!! note
    `BackupTask` passes each script the path of its log as `LOG_FILE`: `<name>_backup.log`, `<name>_remove_old.log` or `<name>_sync_remote.log` in the working directory, which is the task's folder on the local store. The report email attaches it when the step failed, and `main.py` deletes it after that. `backup.log` in that folder keeps the log of every backup, and `remove_old.log` that of the last retention.

### Why a step failed

A step that failed has the reason as its `skip_reason`, for the history and the report. `_run_step` takes it from `why_failed` when the script's exit code says enough, such as for [a source without files](#a-source-without-files), and otherwise from what the script said on stderr: `what_went_wrong()` of `shell.py` picks the first error of rsync or ssh, as those after it often follow from it. `backup.sh` puts rsync's errors in the log, and the first 20 with the last line on stderr too, as there can be one for each file. The history marks a step as *Skipped* when it did not run, which shows in its end being its start, and as *Failed* otherwise.
