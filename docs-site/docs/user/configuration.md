---
icon: lucide/file-code
---

# Configuration

Mnemosynce is configured through a single YAML file (`backup_config.yml`) edited directly in the web UI or with any text editor.

## Minimal example

```yaml
dir_backup_local:  /mnt/backup/local
dir_backup_remote: user@backup-host:/mnt/backup/remote
email_sender:      your.account@gmail.com
email_report:      you@example.com

tasks:
  - name: ServerData
    dir_source: /data
```

## Full example

```yaml
# Where backups are staged locally
dir_backup_local: /mnt/backup/local

# Where the local backup is synced for offsite storage
# Can be user@host:/path (SSH) or a local path
dir_backup_remote: user@backup-host:/mnt/backup/remote

# Gmail address used as the SMTP sender
email_sender: your.account@gmail.com

# Who receives the status report
email_report: you@example.com

# CC'd only when a task fails. Omit or set equal to email_report to disable.
email_admin: admin@example.com

# Global default schedule (optional).
# Applied to all tasks that don't have their own schedule override.
# Cron expression is evaluated in UTC.
schedule:
  cron: "0 4 * * *"   # every day at 04:00 UTC
  enabled: true

tasks:
  - name: ServerData
    dir_source: /data          # local path on this machine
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

  - name: NextcloudDatabase
    # Only the dumps, never the database's own files
    dir_source: user@server:/srv/dumps/nextcloud/
    # Runs on 'server' before the backup copies; see "Databases" below
    before_backup: >-
      docker exec nextcloud-db pg_dump -U nextcloud -Fc nextcloud
      > /srv/dumps/nextcloud/nextcloud.dump.tmp
      && mv /srv/dumps/nextcloud/nextcloud.dump.tmp /srv/dumps/nextcloud/nextcloud.dump
```

## Top-level fields

| Field | Required | Description |
|-------|----------|-------------|
| `dir_backup_local` | Yes | Local directory where task snapshots are stored |
| `dir_backup_remote` | Yes | Remote destination for the final sync step. Use `user@host:/path` for SSH or an absolute path for a locally-mounted drive |
| `email_sender` | Yes | Gmail address used as the From address and SMTP username |
| `email_report` | Yes | Address that receives the status report after every run |
| `email_admin` | No | Additional CC address for failure-only notifications. Omit or leave equal to `email_report` to disable |
| `schedule` | No | Global default schedule applied to all tasks (see below) |
| `tasks` | Yes | List of one or more task definitions (see below) |

## Schedule

The `schedule` section is optional and is managed by the web UI Schedule page, but you can also edit it directly in the YAML file. There are two levels:

**Global schedule** — a top-level `schedule` key that applies to every task with no per-task override.

**Per-task override** — a `schedule` key inside an individual task that overrides the global schedule for that task only.

| Field | Required | Description |
|-------|----------|-------------|
| `cron` | Yes | Standard five-field cron expression evaluated in UTC (e.g. `"0 4 * * *"` for daily at 04:00) |
| `enabled` | Yes | `true` to activate the schedule, `false` to save it without running |

Setting `enabled: false` preserves the cron expression while suspending automatic runs. A task with no `schedule` key inherits the global schedule. A task with `schedule.enabled: false` is excluded from automatic runs even if the global schedule is enabled.

See [Scheduling](scheduling.md) for the full guide including the web UI walkthrough.

## Task fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Unique label used in reports and dashboard. It identifies the task everywhere (working directory, run history, schedule, start button), so a config with two tasks of the same name is refused |
| `dir_source` | Yes | Source to back up. Local absolute path or `user@host:/path` for remote |
| `excludes` | No | List of rsync-style glob patterns to exclude from the backup |
| `before_backup` | No | A shell command that runs before the backup copies, on the machine of `dir_source`. For a database dump; see [Databases](#databases-and-other-data-that-changes-while-it-is-copied) |
| `before_backup_timeout` | No | How long `before_backup` may run, in seconds. Default `3600` (one hour) |

## Source path formats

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

## Databases and other data that changes while it is copied

Copying the files of a running database does not give a backup you can rely on: rsync copies them while the database is writing to them, and a restore of such a copy can be damaged. The same goes for anything that keeps changing files while it runs, such as a mail server's index or a virtual machine's disk.

Back up a **dump** instead: a consistent export the database makes of itself. `before_backup` runs a command that makes the dump right before the backup, and the backup then copies the dump like any other file.

- **Where it runs.** For a remote source (`user@host:/path`) the command runs on that host over SSH, as that user, with the same keys as the backup. For a local source it runs in a shell on the machine running Mnemosynce; in the Docker image that is the container, which has `bash`, `rsync`, `ssh` and Python, but no database tools. A database on the Docker host is therefore best reached as a remote source, `user@dockerhost:/path`.
- **When it fails** (an exit code other than 0, or running longer than `before_backup_timeout`), the backup step fails and nothing is copied; retention and sync are skipped. The run history, the progress view and the report email show the failure, and the email attaches `<task>_before_backup.log` with the end of the command's output. The command itself is not logged.
- **Keep the database's own files out of the source.** Point `dir_source` at a folder for the dumps, or exclude the data folder with `excludes`.
- **No passwords in the command.** It is in your configuration, and an error message may repeat it. Use the database's own way of storing credentials, such as `~/.pgpass` for PostgreSQL or `~/.my.cnf` for MySQL, on the host where the command runs.
- **Write to a temporary name, then rename.** A dump that stops halfway then never replaces the last good one: `... > app.dump.tmp && mv app.dump.tmp app.dump`.

Each snapshot holds the dumps as they were at that backup; retention thins them out like any other snapshot. A dump that changed takes its full size in every snapshot, unlike unchanged files, which are hard links.

=== "PostgreSQL in Docker"

    ```yaml
    - name: AppDatabase
      dir_source: user@server:/srv/dumps/app/
      before_backup: >-
        docker exec app-db pg_dump -U app -Fc app > /srv/dumps/app/app.dump.tmp
        && mv /srv/dumps/app/app.dump.tmp /srv/dumps/app/app.dump
    ```

    The SSH user needs to be allowed to run `docker` on the host (for example by being in the `docker` group). Restore with `pg_restore -d app app.dump`. For every database of the server at once, use `pg_dumpall` and plain SQL instead of `-Fc`.

=== "PostgreSQL"

    ```yaml
    - name: AppDatabase
      dir_source: user@server:/srv/dumps/app/
      before_backup: >-
        pg_dump -h localhost -U app -Fc app > /srv/dumps/app/app.dump.tmp
        && mv /srv/dumps/app/app.dump.tmp /srv/dumps/app/app.dump
    ```

    The password comes from `~/.pgpass` of `user` on `server`.

=== "MySQL / MariaDB in Docker"

    ```yaml
    - name: AppDatabase
      dir_source: user@server:/srv/dumps/app/
      before_backup: >-
        docker exec app-db sh -c 'mariadb-dump --single-transaction -uroot -p"$MARIADB_ROOT_PASSWORD" app'
        > /srv/dumps/app/app.sql.tmp
        && mv /srv/dumps/app/app.sql.tmp /srv/dumps/app/app.sql
    ```

    `--single-transaction` gives a consistent dump of InnoDB tables without locking them. The password stays inside the container, in its own environment. Use `mysqldump` for MySQL.

=== "SQLite"

    ```yaml
    - name: HomeAssistant
      dir_source: user@server:/srv/homeassistant/
      excludes:
        - home-assistant_v2.db*
      before_backup: >-
        sqlite3 /srv/homeassistant/home-assistant_v2.db
        ".backup /srv/homeassistant/backup.db"
    ```

    SQLite's `.backup` makes a consistent copy while the database is in use. For a database in a folder mounted into the Mnemosynce container, Python can make the copy without `sqlite3` installed:
    `python3 -c "import sqlite3; sqlite3.connect('/data/app.db').backup(sqlite3.connect('/data/app-backup.db'))"`

## Retention policy

Mnemosynce applies a fixed retention window — you cannot currently change it per-task. Snapshots older than any of these windows are deleted after each run:

| Granularity | Kept for |
|-------------|---------|
| Daily | 7 days |
| Weekly | 4 weeks |
| Monthly | 12 months |
| Yearly | 5 years |

## Email password

The Gmail app password is never stored in the config file. Supply it through the environment:

=== "Docker"

    ```yaml title="docker-compose.yml"
    environment:
      GMAIL_PASSWORD: "your-16-char-app-password"
    ```

=== "Local / systemd"

    ```bash
    echo "your-app-password" > /etc/mnemosynce/gmail-password
    chmod 600 /etc/mnemosynce/gmail-password
    export GMAIL_PASSWORD_FILE=/etc/mnemosynce/gmail-password
    ```

    [nix-sops](https://github.com/Mic92/sops-nix) users can point `GMAIL_PASSWORD_FILE` at the decrypted secret file.

!!! tip "Gmail app password setup"
    Gmail requires a dedicated app password for SMTP access — your regular Google
    password will not work. See [Gmail app password](gmail-app-password.md) for
    step-by-step instructions.
