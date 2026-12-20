---
icon: lucide/chef-hat
---

# Databases and apps

Copying the files of a running database does not give a backup you can rely on: rsync copies them while the database is writing to them, and a restore of such a copy can be damaged. The same goes for anything that keeps changing files while it runs, such as a mail server's index or a virtual machine's disk.

Back up a **dump** instead: a consistent export the database makes of itself. A task's `before_backup` runs a command that makes the dump right before the backup, and the backup then copies the dump like any other file. The pages in this section are recipes for that: one per database and one per app, each tested with a backup by Mnemosynce and a restore into an empty database or a new install.

## How `before_backup` works

- **Where it runs.** For a remote source (`user@host:/path`) the command runs on that host over SSH, as that user, with the same keys as the backup. For a local source it runs in a shell on the machine running Mnemosynce; in the Docker image that is the container, which has `bash`, `rsync`, `ssh` and Python, but no database tools. A database on the Docker host is therefore best reached as a remote source, `user@dockerhost:/path`.
- **When it fails** (an exit code other than 0, or running longer than `before_backup_timeout`), the backup step fails and nothing is copied; retention and sync are skipped. The run history, the progress view and the report email show the failure, and the email attaches `<task>_before_backup.log` with the end of the command's output. The command itself is not logged.
- **Each snapshot holds the dumps** as they were at that backup; retention thins them out like any other snapshot. A dump that changed takes its full size in every snapshot, unlike unchanged files, which are hard links.

The fields are described in the [configuration guide](../configuration.md#task-fields).

## The rules every recipe follows

- **Keep the database's own files out of the source.** Point `dir_source` at a folder for the dumps, or exclude the database files with `excludes`. Exclude them with a leading `/`, such as `/app.db`: without it the pattern also matches a file of that name in a subfolder, such as the dump `dumps/app.db`.
- **Write to a temporary name, then rename.** A dump that stops halfway then never replaces the last good one: `... > app.dump.tmp && mv app.dump.tmp app.dump`. A failed dump leaves the `.tmp` file behind; the next one overwrites it.
- **No passwords in the command.** It is in your configuration, and an error message may repeat it. In Docker the password stays in the container's own environment; on the host it goes in the database's own credentials file, such as `~/.pgpass`.
- **A pipe only with `pipefail`.** In `dump | gzip > file`, the exit code is that of `gzip`, so a failing dump would go unnoticed. The command runs in the login shell of the SSH user, which may not know `pipefail`. The recipes use the database's own compression instead, such as `pg_dump -Fc`; where you add a pipe, run it with `bash -o pipefail -c '…'`.
- **A longer command goes in a script** on the host, with `before_backup` pointing at it. The [Nextcloud recipe](nextcloud.md) does this.

## The rights of the SSH user

- **Docker.** The recipes for a database in a container run `docker exec`, so the SSH user must be allowed to use Docker, for example by being in the `docker` group. Membership of that group gives the same power as root on that host.
- **The app's files.** An app's files often belong to the user the app runs as in its container, such as `www-data` for Nextcloud or `root` for Home Assistant, and other users cannot always read them. A backup that cannot read a file fails. Back up as a user that can read them, such as `root@server:/srv/nextcloud/`, or give the backup user read access with an ACL: `setfacl -R -m u:backup:rX -m d:u:backup:rX /srv/nextcloud`.

## The parts of a recipe

| Part | What it holds |
| ---- | ------------- |
| **For** | The setup it is for, such as *PostgreSQL in Docker, one database* |
| **Task** | The task's YAML, ready to adapt: the container, database and folder names are examples |
| **Needs** | The tools on the host, the rights of the SSH user, and where the credentials are kept |
| **Restore** | The commands that put the dump back, into an empty database or a new install of the app |
| **Check** | How to see that a dump is good without restoring it |
| **Notes** | Size, locks and pitfalls |
| **Tested** | The version it was tested with, and when |

In the restore steps, `/srv/restore/` stands for the snapshot you copied back to the server; [Restoring files](../restoring.md) says how to pick a snapshot and copy it.

## The recipes

| Databases | Apps |
| --------- | ---- |
| [PostgreSQL](postgresql.md) | [Nextcloud](nextcloud.md) |
| [MySQL and MariaDB](mysql-mariadb.md) | [Home Assistant](home-assistant.md) |
| [SQLite](sqlite.md) | [Immich](immich.md) |
| [MongoDB](mongodb.md) | [Vaultwarden](vaultwarden.md) |
| [Redis](redis.md) | [Paperless-ngx](paperless-ngx.md) |
| | [Forgejo and Gitea](forgejo.md) |

A recipe that no longer works with a newer version is a bug: [report it](https://github.com/mark-me/mnemosynce/issues/new/choose), with the version. A database or app that is missing can be asked for the same way.
