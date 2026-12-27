---
icon: lucide/file-code
---

# Configuration

What Mnemosynce backs up, and where to, is in one file, `backup_config.yml`. Edit its tasks with [the task form](#the-task-form) and the settings for all tasks on [the General page](#the-general-page), or the whole file in the configuration editor, **Settings → :lucide-file-code: Configuration file (YAML)**, or with any text editor. You do not need to know the file to use Mnemosynce: the forms write it for you. The file is in YAML: a name, a colon and a value on each line, where the spaces at the start of a line matter. The [mail server and the push notifications](notifications.md) are not in it: you set those where you start Mnemosynce, such as in `.env`.

![The configuration editor, with backup_config.yml](../images/screens/editor-light.webp#only-light){ .screenshot loading=lazy }
![The configuration editor, with backup_config.yml](../images/screens/editor-dark.webp#only-dark){ .screenshot loading=lazy }

## :lucide-file: Minimal example

```yaml
dir_backup_local:  /mnt/backup/local
dir_backup_remote: user@backup-host:/mnt/backup/remote
email_sender:      your.account@gmail.com
email_report:      you@example.com

tasks:
  - name: ServerData
    dir_source: /mnt/data
```

## :lucide-file-text: Full example

```yaml
# Where backups are staged locally
dir_backup_local: /mnt/backup/local

# Where the local backup is synced for offsite storage
# Can be user@host:/path (SSH) or a local path
dir_backup_remote: user@backup-host:/mnt/backup/remote

# The address reports are from; for Gmail also the login.
# Leave this and email_report out to send no email.
email_sender: your.account@gmail.com

# Who receives the status report
email_report: you@example.com

# Gets a copy when something failed. Omit or set equal to email_report to disable.
email_admin: admin@example.com

# The language of emails and notifications: en (default) or nl
language: nl

# When reports are emailed: every_run (default), failures or weekly
email_when: weekly
email_summary_day: monday     # the day of the weekly summary
email_summary_time: "08:00"   # and its time, in the server's time zone

# The most the sync to the remote store sends per second (optional)
sync_bandwidth_limit: 5M

# Check the newest snapshots against the remote store every month (default true)
monthly_check: true

# How many days, weeks, months and years of snapshots stay (optional; these are the defaults)
retention:
  daily: 7
  weekly: 5
  monthly: 13
  yearly: 6

# Global default schedule (optional).
# For all tasks without a schedule of their own.
# The time is in the server's time zone (TZ).
schedule:
  cron: "0 4 * * *"   # every day at 04:00
  enabled: true

tasks:
  - name: ServerData
    dir_source: /mnt/data      # local path on this machine
    excludes:
      - downloads
      - tmp
      - "*.log"
    # No schedule of its own, so it runs at 04:00 as set above

  - name: DesktopHome
    dir_source: user@desktop:/home/user   # remote source over SSH
    excludes:
      - Downloads/*
      - .cache
      - .Trash
      - ".DS_Store"
    # A schedule of its own: at 22:00 instead of 04:00
    schedule:
      cron: "0 22 * * *"
      enabled: true
    # Warn when this task has had no successful run for 3 days
    stale_after_days: 3
    # Send this task to the remote store at 2 MiB/s at most, not 5
    sync_bandwidth_limit: 2M
    # Keep 2 months of this task and no years; days and weeks as for all tasks
    retention:
      monthly: 2
      yearly: 0

  - name: AppDatabase
    # Only the dumps, never the database's own files
    dir_source: user@server:/srv/dumps/app/
    # A dump on 'server' before the backup copies; see "Databases and apps"
    before_backup:
      postgres:
        container: app-db
        database: app
```

## :lucide-list: Fields for all tasks {#top-level-fields}

| Field | Required | Description |
|-------|----------|-------------|
| `dir_backup_local` | Yes | The folder on this server where the snapshots are kept. On a drive of its own, Mnemosynce notices when [the drive is not mounted](monitoring.md#drive-not-mounted) |
| `dir_backup_remote` | Yes | Where the second copy of the snapshots goes: `user@host:/path` for another machine, or a full path such as `/mnt/usb/backup` for a drive in this server |
| `email_sender` | No | The address reports are from. Leave it out together with `email_report` to [send no email](notifications.md#without-email). It is also the login of the [mail server](notifications.md#the-mail-server), unless `SMTP_USER` is set |
| `email_report` | No | Address that receives the reports. One of the two without the other is refused |
| `email_admin` | No | Gets a copy (CC) of a report when something failed, and of each warning. Leave it out when that is not needed |
| `language` | No | The [language](notifications.md#language) of emails and notifications: `en` (the default) or `nl` |
| `email_when` | No | When reports are emailed: `every_run` (the default), `failures` or `weekly`. See [email reports](notifications.md#email-reports) |
| `email_summary_day` | No | The day of the weekly summary, such as `friday`. Default `monday` |
| `email_summary_time` | No | The time of the weekly summary, in quotes, such as `"18:30"`. Default `"08:00"` |
| `store_warning_days` | No | Warn when the local store would be full within this many days at the pace it fills up, a whole number of 1 or more. Default `14`; see [the local store](space.md#the-local-store) |
| `sync_bandwidth_limit` | No | The most the sync to the remote store sends per second, such as `500K` or `5M`, for every task. Default: no limit; see [the bandwidth of the sync](#the-bandwidth-of-the-sync) |
| `monthly_check` | No | `false` switches off the check of the newest snapshots against the remote store on the first night of each month, and the trial of a restore after it. Default `true`; see [the monthly check](#monthly-check) |
| `retention` | No | How many days, weeks, months and years of snapshots stay: `daily` (default `7`, at least 1), `weekly` (`5`), `monthly` (`13`) and `yearly` (`6`). See [your own numbers](retention.md#your-own-numbers) |
| `schedule` | No | When the tasks run (see below) |
| `tasks` | Yes | What to back up: one task or more (see below) |

## :lucide-calendar-clock: Schedule

The easiest way to set a schedule is the [Schedule page](scheduling.md), and the [task form](#the-task-form) for a task's own: they write these fields for you. There are two places for one:

**The global schedule** — `schedule` at the top of the file, for every task without one of its own.

**A task's own schedule** — `schedule` within a task, for that task only, instead of the global one.

| Field | Required | Description |
|-------|----------|-------------|
| `cron` | Yes | When it runs, as a [cron expression](scheduling.md#cron-expression-reference) in the server's [time zone](scheduling.md#the-time-zone), such as `"0 4 * * *"` for every day at 04:00 |
| `enabled` | Yes | `true` to activate the schedule, `false` to save it without running. The editor refuses a schedule without it, or with a value other than `true` or `false` |

With `enabled: false` the schedule is kept but does not run. In a task, that switches off the runs of that task only, also when the global schedule is on.

## :lucide-sliders-horizontal: The General page

**Settings → :lucide-sliders-horizontal: General** has a form for the settings that concern every task: the local and the remote store, the email addresses, when reports are emailed, the days before the local store is full at which you are warned, the bandwidth limit of the sync, how many snapshots stay and the monthly check. Each has a short line on how to fill it in; the question mark behind it leads to more.

![The General page, with the form for the settings of every task](../images/screens/general-light.webp#only-light){ .screenshot loading=lazy }
![The General page, with the form for the settings of every task](../images/screens/general-dark.webp#only-dark){ .screenshot loading=lazy }

- **More settings** holds what you rarely set: the warning before the store is full, the bandwidth limit of the sync, [what is kept](retention.md#your-own-numbers) and the monthly check. It is folded, says what is set in it, such as *Speed limit 5M*, or *Everything as standard*, and opens by itself when something in it is wrong.
- **Email** can be switched off: no email is sent then, and a save takes the addresses out of the configuration.
- **A field left empty** is taken out of the configuration, so its default counts.
- **The remote store** is a folder on this server, or a login and a folder on another machine; the machines already in the configuration are offered. Another machine leads to the connection test after the save.
- **A changed store** is written only after you confirm it, as [the snapshots do not move along](#another-store). So are numbers that [keep less](retention.md#keeping-less).
- **When reports are emailed** can be chosen while email is off too: the choice counts once email is on. The day and time are for the weekly summary. See [email reports](notifications.md#email-reports).
- **When the tasks run** is set on the [Schedule page](scheduling.md).
- **The mail server and the notifications** have a card below the form, which names what is set and tests it. The test email uses the addresses as they were saved, so save a changed address first. You change the server and the service [where you start Mnemosynce](notifications.md#the-mail-server).

The form is checked as you type, with the same checks and messages as a save in the YAML editor. It writes the same `backup_config.yml`, and only the lines of a setting you changed: the comments and everything else stay as they were. Every save is kept in [the history of the configuration](#the-history-of-the-configuration). A file that is not valid YAML cannot be changed here: the page then says so, and links to the line in the editor.

### Another store {#another-store}

Mnemosynce does not move snapshots. After you change a store, on the General page or in the YAML editor:

- **Another local store**: the snapshots stay in the old one, where Mnemosynce no longer shows them or cleans them up. The next backup starts from nothing in the new store, so it copies every file again. The copies of the old snapshots stay on the remote store, and are not cleaned up any more either.
- **Another remote store**: the copies stay in the old one, and are not cleaned up any more. The next backup sends every snapshot of the local store to the new one, which can take long.

To take the snapshots along to a new local store, copy the whole store there yourself before you change it, while no backup is running:

```bash
sudo rsync -aH --numeric-ids /old/store/ /new/store/
```

`-H` keeps the files that the snapshots share as one file; without it, the copy takes many times the space. The next backup then goes on where the last one was. In Docker, these are the folders on the server, and the new one has to be [mounted in the container](docker.md) too.

## :lucide-square-pen: The task form

**Settings → :lucide-list-checks: Tasks** lists the tasks, each with **Edit**, and **Add a task**. The form shows every field of a task, each with a short line on how to fill it in: the name, the source, the excludes, what runs before the backup and the schedule, and under **More settings** the bandwidth limit of its sync, [what is kept](retention.md#your-own-numbers) and when it counts as late. It writes the same `backup_config.yml` as the YAML editor, so a task saved in the form is in the editor, and the other way round.

![The task form, editing a task](../images/screens/task-form-light.webp#only-light){ .screenshot loading=lazy }
![The task form, editing a task](../images/screens/task-form-dark.webp#only-dark){ .screenshot loading=lazy }

- **The source** is a folder on this server, or a login and a folder on another machine; the machines already in the configuration are offered.
- **Databases and apps in the source** are named below it, with [what to do about them](databases/index.md#found-in-the-source): *Use this* fills in the dump and what to leave out.
- **Before the backup**: nothing, a [ready-made database dump](databases/index.md#ready-made-dump-settings), with only the names that database takes, or a command of your own, with a time limit. A dump makes a consistent copy of a database, which the backup then takes. **Add another** is for [more than one](databases/index.md#more-than-one), and **Remove** takes one out; they run in the order they are in, and the time limit is for all of them.
- **The schedule**: the global one, one of its own, which goes before the global one, or none, so the task runs only when you start it. The next runs show below it.
- **More settings** is folded, as most tasks need nothing in it. It says what is set in it, such as *Late after 3 days*, and opens by itself when something in it is wrong. Closed, it is saved the same. An empty number under *What is kept* follows the General page, and shows the number that counts.

**Checked as you type**, with the same checks and messages as a save in the YAML editor: a name another task has, a value that is not valid. The form also says when a local folder is not there, and when Mnemosynce has no trusted host key for the machine yet, with a link to the Machines page. A save is refused for the same reasons as in the editor, and one that [keeps less](retention.md#keeping-less) is confirmed first.

**The rest of the file stays as it was**: its comments, the order of the tasks and fields, and fields the form does not show, also within the task. Only what you changed is written again, in a list only the items you changed. Going from one command or database before the backup to more, or back to one, writes that field again, without the comments within it. A comment on a line of its own stays when you delete the task below it.

!!! warning "Renaming or deleting a task keeps its snapshots"
    The snapshots and the history of a task are kept under its name. A renamed task starts afresh, with a new folder and history; the snapshots of the old name stay where they are. **Delete** takes a task out of the configuration and says where its snapshots are: they stay until you remove them by hand.

A save that changes a remote machine leads to the connection test, as a save in the editor does. Every save is kept in [the history of the configuration](#the-history-of-the-configuration).

## :lucide-list-checks: Task fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | The name of the task, in the web UI, the reports and as the folder of its snapshots, so without a slash. Put a number in quotes, such as `"2024"`. Two tasks cannot have the same name: neither runs |
| `dir_source` | Yes | The folder to back up: its full path on this server, or `user@host:/path` on another machine. A store that lies in it, such as `/srv/backups` in `/srv`, is left out by itself, also when Docker mounts the two under different paths |
| `excludes` | No | What to leave out: names of files and folders, where `*` stands for anything, such as `"*.log"` or `.cache`. One that ends in a slash, such as `cache/`, is about folders only. A list, or one name. Put a number in quotes |
| `keep_large_files` | No | [Large files that keep changing](large-files.md#keep-it) that you want in the backup, by their path from the source: the task form does not ask about them again. It changes nothing in the backup |
| `before_backup` | No | A shell command that runs before the backup copies, on the machine of `dir_source`, or a database with its names, from which Mnemosynce writes the command, or [a list of these](databases/index.md#more-than-one). For a database dump; see [Databases and apps](databases/index.md) and [ready-made dump settings](databases/index.md#ready-made-dump-settings) |
| `before_backup_timeout` | No | How long `before_backup` may run, a list as a whole, in seconds. Default `3600` (one hour) |
| `stale_after_days` | No | Warn when the task has had no successful run for longer than this many days, a whole number of 1 or more. Default: the longest time between two runs of its schedule, plus a day; see [A backup that stopped](monitoring.md#a-backup-that-stopped) |
| `sync_bandwidth_limit` | No | The most the sync of this task sends per second; goes before the one at the top, and `0` means no limit for this task. See [the bandwidth of the sync](#the-bandwidth-of-the-sync) |
| `retention` | No | The same four numbers for this task. One it does not set comes from the `retention` at the top. See [your own numbers](retention.md#your-own-numbers) |

## :lucide-folder-tree: Source path formats

=== "Local"

    ```yaml
    dir_source: /home/user
    ```

    A folder on the server that runs Mnemosynce.

=== "Remote (SSH)"

    ```yaml
    dir_source: user@hostname:/home/user
    ```

    A folder on another machine. Mnemosynce logs in there with an SSH key; [SSH keys](ssh-keys.md) says how to make one and put it on that machine.

    A folder in the home folder of that login can be written as `user@hostname:~/photos`.

## :lucide-database: Databases and other data that changes while it is copied

Copying the files of a running database does not give a backup you can rely on: rsync copies them while the database is writing to them, and a restore of such a copy can be damaged. Back up a **dump** instead, a consistent export the database makes of itself: `before_backup` runs the command that makes it, right before the backup copies.

[Databases and apps](databases/index.md) explains how `before_backup` runs and what a good dump command looks like, and has tested recipes, with how to restore, for PostgreSQL, MySQL and MariaDB, SQLite, MongoDB and Redis, and for Nextcloud, Home Assistant, Immich, Vaultwarden, Paperless-ngx and Forgejo.

## :lucide-gauge: The bandwidth of the sync

The sync sends everything new to the remote store at full speed. To a remote store at another address that goes over the upload of the internet line, which a large change, such as a folder of photos, can fill for hours. `sync_bandwidth_limit` leaves room for the rest of the house:

```yaml
sync_bandwidth_limit: 5M      # for every task

tasks:
  - name: Photos
    dir_source: /mnt/pool/photos
    sync_bandwidth_limit: 2M  # for this task
```

- **The value** is an amount per second: `500K` is 500 kilobytes, `1.5M` one and a half megabytes, `1G` a gigabyte. `0` means no limit. Internet speeds are often given in megabits; eight of those make one megabyte, so a line with 40 megabits of upload does at most `5M`.
- **A limit in a task** goes before the one at the top; `0` in a task means no limit for that task.
- **Only the sync** is limited: the backup from the sources usually runs over the local network, and is not.
- **The limit is an average**: the speed goes up and down around it.

!!! warning "A number needs a unit"

    `sync_bandwidth_limit: 5000000` is refused, as it would be read as a much higher limit than it looks. Write `5M`.

The [Activity page](monitoring.md#progress-bars) shows the speed of the sync next to the limit, so you can see it working. To check what one upload of a size takes: 10 GB at `5M` takes about half an hour.

## :lucide-shield-check: Monthly check

On the first night of each month, Mnemosynce reads the newest snapshot of each task that was sent to the remote store, and compares what is in every file with the copy there, at an hour from 01:00 to 05:00 at which no backup is scheduled. After that it [tries a restore](checking.md#trying-a-restore) of a few files of each task. A fault is emailed at once. [Checking a snapshot](checking.md) says what it finds, and how to check a snapshot by hand.

!!! note "It takes time"

    The check reads every file on both sides, so on a large store it takes hours, and the disks are busy. A scheduled backup waits until it has finished.

A restart of Mnemosynce in that night, such as an update of the container, does not skip it: up to 06:00 what did not start yet is planned again.

To switch it off:

```yaml
monthly_check: false
```

## :lucide-rotate-ccw: Earlier settings {#the-history-of-the-configuration}

Every save of the configuration is kept: from the editor, the General page, the task form, the setup wizard, the Schedule page and an [import](docker.md#moving-to-another-server). **Settings → :lucide-rotate-ccw: Earlier settings** lists every version, newest first, with its time, where it came from, and what changed against the version before: lines removed in red, lines added in green.

![The history of the configuration: each version with what it changed](../images/screens/config-history-light.webp#only-light){ .screenshot loading=lazy }
![The history of the configuration: each version with what it changed](../images/screens/config-history-dark.webp#only-dark){ .screenshot loading=lazy }

**:lucide-rotate-ccw: Back to this version** shows what putting that version back changes in the configuration as it is now. **Put this version back** then saves it, with the same checks as a save in the editor. When that version [keeps less](retention.md#keeping-less), the page names the snapshots that would go. Once put back, it is the newest version, and can be undone in its turn. A version that no longer passes the checks, for example because a field it uses has since been renamed, shows why and cannot be put back as it is; **Open in the editor** opens it to fix, and nothing is written until you save.

An edit of `backup_config.yml` outside Mnemosynce, such as with a text editor on the server, is kept too: before the next save, a file that differs from the last version kept is kept first, marked *Changed outside Mnemosynce*. The first save keeps the file as it was found, before the history began.

!!! tip "A version is a plain file"
    The versions are in `config_history/` in the data folder, next to `backup_config.yml`, one file per version, named after its time in UTC and where it came from, such as `20261221-113005-123456-editor.yml`. All are kept: a configuration is a few kilobytes. A backup of the data folder keeps them, and without the web UI a version is put back by copying it over `backup_config.yml`.

## :lucide-corner-down-right: On a page of its own {#moved}

- [Retention policy](retention.md){ #retention-policy }, and [when the server's clock is wrong](retention.md#wrong-clock){ #wrong-clock }
- [The mail server](notifications.md#the-mail-server){ #the-mail-server }, also [without a login](notifications.md#a-mail-server-without-a-login){ #a-mail-server-without-a-login }, and [without email](notifications.md#without-email){ #without-email }
- [Push notifications](notifications.md#push-notifications){ #push-notifications }
