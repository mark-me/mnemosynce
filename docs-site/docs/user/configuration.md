---
icon: lucide/file-code
---

# Configuration

Mnemosynce is configured through a single YAML file (`backup_config.yml`): its tasks with [the task form](#the-task-form), and all of it in the YAML editor of the web UI or with any text editor.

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

# When reports are emailed: every_run (default), failures or weekly
email_when: weekly
email_summary_day: monday     # the day of the weekly summary
email_summary_time: "08:00"   # and its time, in the server's time zone

# The most the sync to the remote store sends per second (optional)
sync_bandwidth_limit: 5M

# Check the newest snapshots against the remote store every month (default true)
monthly_check: true

# Global default schedule (optional).
# Applied to all tasks that don't have their own schedule override.
# The cron expression is in the server's time zone (TZ).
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
    # No schedule key — inherits the global 04:00 schedule

  - name: DesktopHome
    dir_source: user@desktop:/home/user   # remote source over SSH
    excludes:
      - Downloads/*
      - .cache
      - .Trash
      - ".DS_Store"
    # Per-task override — runs at 22:00 instead of the global 04:00
    schedule:
      cron: "0 22 * * *"
      enabled: true
    # Warn when this task has had no successful run for 3 days
    stale_after_days: 3
    # Send this task to the remote store at 2 MiB/s at most, not 5
    sync_bandwidth_limit: 2M

  - name: AppDatabase
    # Only the dumps, never the database's own files
    dir_source: user@server:/srv/dumps/app/
    # A dump on 'server' before the backup copies; see "Databases and apps"
    before_backup:
      postgres:
        container: app-db
        database: app
```

## :lucide-list: Top-level fields

| Field | Required | Description |
|-------|----------|-------------|
| `dir_backup_local` | Yes | Local directory where task snapshots are stored |
| `dir_backup_remote` | Yes | Remote destination for the final sync step. Use `user@host:/path` for SSH or an absolute path for a locally-mounted drive |
| `email_sender` | No | The address reports are from. Leave it out together with `email_report` to [send no email](#without-email). It is also the login of the [mail server](#the-mail-server), unless `SMTP_USER` is set |
| `email_report` | No | Address that receives the reports. One of the two without the other is refused |
| `email_admin` | No | Gets a copy (CC) of a report when something failed. Omit or leave equal to `email_report` to disable |
| `email_when` | No | When reports are emailed: `every_run` (the default), `failures` or `weekly`. See [email reports](monitoring.md#email-reports) |
| `email_summary_day` | No | The day of the weekly summary, such as `friday`. Default `monday` |
| `email_summary_time` | No | The time of the weekly summary, in quotes, such as `"18:30"`. Default `"08:00"` |
| `store_warning_days` | No | Warn when the local store would be full within this many days at the pace it fills up, a whole number of 1 or more. Default `14`; see [the local store](monitoring.md#the-local-store) |
| `sync_bandwidth_limit` | No | The most the sync to the remote store sends per second, such as `500K` or `5M`, for every task. Default: no limit; see [the bandwidth of the sync](#the-bandwidth-of-the-sync) |
| `monthly_check` | No | `false` switches off the check of the newest snapshots against the remote store on the first night of each month. Default `true`; see [the monthly check](#monthly-check) |
| `schedule` | No | Global default schedule applied to all tasks (see below) |
| `tasks` | Yes | List of one or more task definitions (see below) |

## :lucide-history: Schedule

The `schedule` section is optional and is managed by the web UI Schedule page, but you can also edit it directly in the YAML file. There are two levels:

**Global schedule** — a top-level `schedule` key that applies to every task with no per-task override.

**Per-task override** — a `schedule` key inside an individual task that overrides the global schedule for that task only.

| Field | Required | Description |
|-------|----------|-------------|
| `cron` | Yes | Standard five-field cron expression, in the server's [time zone](scheduling.md#the-time-zone) (e.g. `"0 4 * * *"` for daily at 04:00) |
| `enabled` | Yes | `true` to activate the schedule, `false` to save it without running. The editor refuses a schedule without it, or with a value other than `true` or `false` |

Setting `enabled: false` preserves the cron expression while suspending automatic runs. A task with no `schedule` key inherits the global schedule. A task with `schedule.enabled: false` is excluded from automatic runs even if the global schedule is enabled.

See [Scheduling](scheduling.md) for the full guide including the web UI walkthrough.

## :lucide-square-pen: The task form

**Settings → :lucide-list-checks: Tasks** lists the tasks, each with **Edit**, and **Add a task**. The form shows every field of a task with a line on what it does: the name, the source, the excludes, what runs before the backup, the schedule, the bandwidth limit of its sync and when it counts as late. It writes the same `backup_config.yml` as the YAML editor, so a task saved in the form is in the editor, and the other way round.

![The task form, editing a task](../images/screens/task-form-light.webp#only-light){ .screenshot loading=lazy }
![The task form, editing a task](../images/screens/task-form-dark.webp#only-dark){ .screenshot loading=lazy }

- **The source** is a folder on this server, or a login and a folder on another machine; the machines already in the configuration are offered.
- **Before the backup**: nothing, a [ready-made database dump](databases/index.md#ready-made-dump-settings), with only the names that database takes, or a command of your own, each with its time limit.
- **The schedule**: the global one, one of its own, or none, so the task runs only when you start it. The next runs show below it.

**Checked as you type**, with the same checks and messages as a save in the YAML editor: a name another task has, a value that is not valid. The form also says when a local folder is not there, and when Mnemosynce has no trusted host key for the machine yet, with a link to the Connections page. A save is refused for the same reasons as in the editor.

**The rest of the file stays as it was**: its comments, the order of the tasks and fields, and fields the form does not show, also within the task. Only a field you changed is written again; a field that changes loses the comments within it.

!!! warning "Renaming or deleting a task keeps its snapshots"
    The name is the task's folder in both stores and the key of its run history. A renamed task starts afresh, with a new folder and history; the snapshots of the old name stay where they are. **Delete** takes a task out of the configuration and says where its snapshots are: they stay until you remove them by hand.

A save that changes a remote machine leads to the connection test, as a save in the editor does. Every save is kept in [the history of the configuration](#the-history-of-the-configuration).

## :lucide-list-checks: Task fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Unique label used in reports and dashboard. It identifies the task everywhere (working directory, run history, schedule, start button), so a config with two tasks of the same name is refused |
| `dir_source` | Yes | Source to back up. Local absolute path or `user@host:/path` for remote |
| `excludes` | No | List of rsync-style glob patterns to exclude from the backup |
| `before_backup` | No | A shell command that runs before the backup copies, on the machine of `dir_source`, or a database with its names, from which Mnemosynce writes the command. For a database dump; see [Databases and apps](databases/index.md) and [ready-made dump settings](databases/index.md#ready-made-dump-settings) |
| `before_backup_timeout` | No | How long `before_backup` may run, in seconds. Default `3600` (one hour) |
| `stale_after_days` | No | Warn when the task has had no successful run for longer than this many days, a whole number of 1 or more. Default: the longest time between two runs of its schedule, plus a day; see [A backup that stopped](monitoring.md#a-backup-that-stopped) |
| `sync_bandwidth_limit` | No | The most the sync of this task sends per second; goes before the one at the top, and `0` means no limit for this task. See [the bandwidth of the sync](#the-bandwidth-of-the-sync) |

## :lucide-folder-tree: Source path formats

=== "Local"

    ```yaml
    dir_source: /home/user
    ```

    Backs up a directory on the same machine running Mnemosynce.

=== "Remote (SSH)"

    ```yaml
    dir_source: user@hostname:/home/user
    ```

    Backs up from a remote machine over SSH. The backup server's SSH key must be in `~/.ssh/authorized_keys` on the remote host. See [SSH keys](ssh-keys.md).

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

- **The value** is bytes per second, with one of rsync's units: `K`, `M` or `G` for 1024, 1024² or 1024³ (`KB`, `MB` and `GB` for 1000, 1000², 1000³), such as `500K` or `1.5M`. It is rsync's `--bwlimit`. The smallest limit is 512 bytes per second; `0` means no limit.
- **A limit in a task** goes before the one at the top; `0` in a task means no limit for that task.
- **Only the sync** is limited: the backup from the sources usually runs over the local network, and is not.
- **The limit is an average**: rsync sends in bursts and pauses to keep to it.

!!! warning "A number needs a unit"

    `sync_bandwidth_limit: 5000000` is refused: rsync would read a number without a unit as kibibytes per second, which makes it about 5 GB/s. Write `5M`, or `5MB` for 5,000,000 bytes per second.

The [progress view](monitoring.md#progress-bars) shows the speed of the sync next to the limit, so you can see it working. To check what one upload of a size takes: 10 GB at `5M` takes about half an hour.

## :lucide-shield-check: Monthly check

On the first night of each month, Mnemosynce reads the newest snapshot of each task that was sent to the remote store, and compares it with the copy there by checksum, at an hour from 01:00 to 05:00 at which no backup is scheduled. A fault is emailed at once. [Checking a snapshot](restoring.md#checking-a-snapshot) says what it finds, and how to check a snapshot by hand.

!!! note "It takes time"

    The check reads every file on both sides, so on a large store it takes hours, and the disks are busy. A scheduled backup waits until it has finished.

A restart of Mnemosynce in that night, such as an update of the container, does not skip it: up to 06:00 the check is planned again, unless it started already.

To switch it off:

```yaml
monthly_check: false
```

## :lucide-rotate-ccw: The history of the configuration

Every save of the configuration is kept: from the editor, the task form, the setup wizard, the Schedule page and an [import](docker.md#moving-to-another-server). **:lucide-history: History**, at the top of the configuration editor, lists every version, newest first, with its time, where it came from, and what changed against the version before: lines removed in red, lines added in green.

![The history of the configuration: each version with what it changed](../images/screens/config-history-light.webp#only-light){ .screenshot loading=lazy }
![The history of the configuration: each version with what it changed](../images/screens/config-history-dark.webp#only-dark){ .screenshot loading=lazy }

**:lucide-rotate-ccw: Back to this version** shows what putting that version back changes in the configuration as it is now. **Put this version back** then saves it, with the same checks as a save in the editor: it becomes the newest version, and can be undone in its turn. A version that no longer passes the checks, for example because a field it uses has since been renamed, shows why and cannot be put back as it is; **Open in the editor** opens it to fix, and nothing is written until you save.

An edit of `backup_config.yml` outside Mnemosynce, such as with a text editor on the server, is kept too: before the next save, a file that differs from the last version kept is kept first, marked *Changed outside Mnemosynce*. The first save keeps the file as it was found, before the history began.

!!! tip "A version is a plain file"
    The versions are in `config_history/` in the data folder, next to `backup_config.yml`, one file per version, named after its time in UTC and where it came from, such as `20261221-113005-123456-editor.yml`. All are kept: a configuration is a few kilobytes. A backup of the data folder keeps them, and without the web UI a version is put back by copying it over `backup_config.yml`.

## :lucide-calendar-days: Retention policy

Mnemosynce applies a fixed retention window — you cannot currently change it per-task. After each backup, a snapshot is kept when one of these rules keeps it, and deleted otherwise:

| Rule | Keeps |
|------|-------|
| Daily | The snapshot of each of the last 7 days, today included |
| Weekly | The first snapshot of this week and of each of the 4 weeks before; a week starts on Monday |
| Monthly | The first snapshot of this month and of each of the 12 months before |
| Yearly | The first snapshot of this year and of each of the 5 years before |

The **Kept** column on the [Snapshots page](restoring.md#browsing-a-snapshot-in-the-web-ui) of a task, and on its page under [Where the space goes](monitoring.md#where-the-space-goes), shows per snapshot the rules that keep it, as badges, and the last day they do: *until 2027-12-31*. The first backup after that day removes it. Below the table is what each badge means. The date follows from the rules, as of today:

| Rule | Kept until |
|------|------------|
| Daily | 6 days after the snapshot |
| Weekly | The Sunday 4 weeks after the week it was made in |
| Monthly | The last day of the same month a year later |
| Yearly | 31 December, 5 years later |

A snapshot with more than one rule, such as the first snapshot of a year, which is also the first of its month, is kept until the latest of them. *Goes at the next backup* means no rule keeps it any more: the next backup's retention removes it.

### When the server's clock is wrong {#wrong-clock}

The rules count from the day the backup runs, so they need a clock that is right. A server without a clock battery can start with an old date, until it fetches the time from the network. Mnemosynce guards your snapshots against that:

- **The clock is behind**: a snapshot dated after today always stays.
- **The clock is far ahead**: when there is more than a year between two of the 7 newest snapshots, no old snapshots are removed and nothing is sent to the remote store. The run fails, and the [history](monitoring.md#full-history) says between which dates the gap is. Check the clock, and remove the folder of the snapshot with the wrong date from the local store. When both dates are right, as after a pause of more than a year, wait: it ends by itself once there are 7 snapshots after the gap.

A clock that is less than a year ahead is not noticed. The first snapshots of the months and years then stay, but daily and weekly ones can go too early. `timedatectl` shows whether the clock of your server is synchronized.

## :lucide-mail: The mail server

Reports go through an SMTP server that is set in the environment, never in `backup_config.yml`, so its password is not in the configuration file. Without `SMTP_HOST` they go through Gmail.

| Variable | Description |
|----------|-------------|
| `SMTP_HOST` | The mail server, such as `smtp.fastmail.com`. Without it, Gmail is used (see below) |
| `SMTP_SECURITY` | `starttls`: a connection that is encrypted after it opens, usually on port 587; `ssl`: encrypted from the start, usually on port 465; `none`: not encrypted, only [without a login](#a-mail-server-without-a-login). Without it, port 465 means `ssl` and any other port `starttls` |
| `SMTP_PORT` | The port. Default `587` with `starttls`, `465` with `ssl`, `25` with `none` |
| `SMTP_USER` | The login. Default: `email_sender` |
| `SMTP_PASSWORD` | The password, or `SMTP_PASSWORD_FILE` with the path of a file that holds it |
| `SMTP_LOGIN` | `none` for [a server without a login](#a-mail-server-without-a-login), instead of `SMTP_USER` and `SMTP_PASSWORD` |

Mnemosynce encrypts the connection, and checks the certificate of the server; a server that offers neither SSL nor STARTTLS is refused, unless `SMTP_SECURITY` is `none`.

=== "Docker"

    ```ini title=".env"
    SMTP_HOST=smtp.fastmail.com
    SMTP_SECURITY=ssl
    SMTP_USER=you@fastmail.com
    SMTP_PASSWORD=your-app-password
    ```

=== "Local / systemd"

    ```bash
    echo "your-app-password" > /etc/mnemosynce/smtp-password
    chmod 600 /etc/mnemosynce/smtp-password
    export SMTP_HOST=smtp.fastmail.com SMTP_SECURITY=ssl
    export SMTP_PASSWORD_FILE=/etc/mnemosynce/smtp-password
    ```

    [nix-sops](https://github.com/Mic92/sops-nix) users can point `SMTP_PASSWORD_FILE` at the decrypted secret file.

**Gmail** is used when `SMTP_HOST` is not set: `smtp.gmail.com` on port 465 with SSL, `email_sender` as the login, and `GMAIL_PASSWORD` (or `GMAIL_PASSWORD_FILE`) as its password. That password is an app password, not the password of the Google account; [Gmail app password](gmail-app-password.md) says how to make one.

Test the settings on **:lucide-settings: Settings → :lucide-wifi: Connections**: the **Email** card names the server that is set, or says that its settings are not complete, and **Run test** sends a test email through it, saying which step failed if one does. When the mail server cannot be used, a backup still runs and is stored; the report is not sent, and the application log says why.

### A mail server without a login

A mail relay in your network takes mail from the machines around it without a login, and passes it on. Set `SMTP_LOGIN` to `none` to send through it:

```ini title=".env"
SMTP_HOST=relay.lan
SMTP_LOGIN=none
SMTP_SECURITY=none
```

- **`SMTP_LOGIN=none` is set on purpose**: without it, a password that is missing is reported as missing. Leave `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_PASSWORD_FILE` out; together with one of them it is refused.
- **`SMTP_SECURITY=none`** sends without encryption, on port 25 unless `SMTP_PORT` says otherwise. It works only with `SMTP_LOGIN=none`, so a password never goes over the network in the clear. Leave it out when the relay offers STARTTLS with a certificate that can be checked; one with a certificate of its own needs `none`.
- **The reports can then be read on the network** between Mnemosynce and the relay: they name your tasks, paths and errors. Use it only for a relay in a network you trust.

The **Email** card on the Connections page then shows *no login*, and *not encrypted* where that is set. When the test says that the server refused the message, the relay may need a login after all, or not take mail from this machine: allow its address in the settings of the relay.

### Without email

Leave `email_sender` and `email_report` both out of the configuration, and Mnemosynce sends no email: no reports, no weekly summary and no warnings. Set [push notifications](#push-notifications) instead, or the dashboard is the only place that shows a failure; it says so with a warning as long as neither is set.

## :lucide-bell: Push notifications

Mnemosynce can send a short message to your phone or another service when something needs a look, next to the emails or instead of them. [How you hear that something is wrong](monitoring.md#how-you-hear-that-something-is-wrong) says when. It is off until you set it, in the environment, as the [mail server](#the-mail-server) is: never in `backup_config.yml`, as the address can be as good as a password.

| Variable | Description |
|----------|-------------|
| `NOTIFY_SERVICE` | `ntfy`, `gotify` or `webhook`. Without it there are no notifications |
| `NOTIFY_URL` | The address the message goes to, see below, or `NOTIFY_URL_FILE` with the path of a file that holds it |
| `NOTIFY_TOKEN` | The token the service asks for, or `NOTIFY_TOKEN_FILE` with the path of a file that holds it |
| `WEB_URL` | The address of this web UI, such as `http://homeserver:5003`, for a link in the message. Without it the message has no link |

=== "ntfy"

    `NOTIFY_URL` is the server followed by the topic. `NOTIFY_TOKEN` is an access token, for a topic that needs one.

    ```ini title=".env"
    NOTIFY_SERVICE=ntfy
    NOTIFY_URL=https://ntfy.example.org/backups
    NOTIFY_TOKEN=tk_your-access-token
    WEB_URL=http://homeserver:5003
    ```

=== "Gotify"

    `NOTIFY_URL` is the server, and `NOTIFY_TOKEN` the token of an application you make in Gotify under **Apps**.

    ```ini title=".env"
    NOTIFY_SERVICE=gotify
    NOTIFY_URL=https://gotify.example.org
    NOTIFY_TOKEN=your-application-token
    WEB_URL=http://homeserver:5003
    ```

=== "Webhook"

    For anything else that takes a message, such as Home Assistant. `NOTIFY_URL` gets a `POST` with JSON; a `NOTIFY_TOKEN` is sent as `Authorization: Bearer`.

    ```ini title=".env"
    NOTIFY_SERVICE=webhook
    NOTIFY_URL=http://homeassistant.lan:8123/api/webhook/your-webhook-id
    WEB_URL=http://homeserver:5003
    ```

    ```json title="What the address gets"
    {
      "app": "mnemosynce",
      "event": "run_failed",
      "problem": true,
      "title": "Backup failed: ServerData",
      "message": "ServerData: the sync step failed",
      "url": "http://homeserver:5003"
    }
    ```

    `event` is `run_failed`, `backups_stopped`, `store`, `check`, `email_failed` or `test`. `problem` is `false` when a warning is over, and for a test.

!!! warning "A public server reads along"

    A notification names your tasks and what is wrong with them. With a server of someone else, such as `ntfy.sh`, that goes to them, and on `ntfy.sh` anyone who knows the topic can read it. Run [ntfy](https://docs.ntfy.sh/install/) or [Gotify](https://gotify.net/docs/install) yourself, for example in a container next to Mnemosynce, or at least choose a topic that nobody can guess. An address that starts with `http://` is not encrypted: use it only in a network you trust.

Test the settings on **:lucide-settings: Settings → :lucide-wifi: Connections**: the **Notifications** card names the service and its server, or says what is wrong with the settings, and **Run test** sends a notification, saying why when it does not arrive at the service. A redirect is not followed: set the address the server sends on to.
