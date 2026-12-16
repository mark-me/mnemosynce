---
icon: lucide/chef-hat
---

# Recipes for databases and apps

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../roadmap.md#v060-a-backup-you-can-trust) | Planned: after [a command before the backup](before-backup.md) | [#71](https://github.com/mark-me/mnemosynce/issues/71) | [A command before the backup](before-backup.md) |

## Why

[A command before the backup](before-backup.md) makes a database dump possible, but leaves the command to you, and the right command differs per database, per app and per way it is installed. A dump that is made wrong is often found out only on the day it has to be restored. The guide's four examples cover the most common databases, but not the apps self-hosters actually run, where the database is only part of what has to be backed up.

## What you see

A user guide page, *Backing up databases and apps*, with the explanation of dumps that is now in the configuration guide, and then one recipe per database and per app. The configuration guide keeps the `before_backup` fields and links to the page.

Every recipe has the same parts:

| Part | What it holds |
| ---- | ------------- |
| **For** | The setup it is for, such as *PostgreSQL in Docker, one database* |
| **Task** | The task's YAML, ready to adapt |
| **Needs** | The tools on the host, the rights of the SSH user (such as the `docker` group) and where the credentials are kept |
| **Restore** | The commands that put the dump back, into an empty database or a new install of the app |
| **Check** | How to see that a dump is good without restoring it, such as `pg_restore --list` |
| **Notes** | Size, compression, locks and pitfalls |
| **Tested** | The version it was tested with, and when |

The recipes:

- **Databases**: PostgreSQL, MySQL and MariaDB, SQLite, MongoDB and Redis, each in Docker and installed on the host where the two differ.
- **Apps**: Nextcloud, Home Assistant, Immich, Vaultwarden, Paperless-ngx, and Forgejo or Gitea. An app recipe says which folders hold its data next to the database, and links to the database recipe it uses.

## Rules

- **Tested by hand before it is published**: a backup with Mnemosynce, then a restore from the snapshot into an empty database or a new install, and the app or the data checked after it. The recipe names the version and the date. A recipe that is reported not to work any more is tested again, or marked as untested until it is.
- **The commands follow the guide's rules**: a dump is written under a temporary name and renamed when it is complete, no password is in the command, and the database's own files are kept out of the source.
- **A pipe only with `pipefail`.** In `dump | gzip > file`, the exit code is that of `gzip`, so a failing dump would go unnoticed. The command runs in the login shell of the SSH user, which may not know `pipefail`; a recipe with a pipe runs it with `bash -o pipefail -c '…'`, or uses the database's own compression instead, such as `pg_dump -Fc`.
- **Docker first.** Most self-hosted databases run in a container, so that variant comes first, with the database's tools inside the container and the dump written on the host.
- **An app's own backup is used** when it makes one, such as the database dumps Immich makes by itself: the recipe backs up those, and needs no `before_backup`.
- **A recipe has its own heading**, so it can be linked to and the link keeps working.

## Not included

- Ready-made settings per database in the configuration, such as `before_backup: {postgres: {container: app-db}}`. The recipes come first; if the same few keep coming back, that is an [idea](../ideas.md#backups).
- Automatic tests of the recipes against real databases.
- A recipe for every app. The list grows with what people use and ask for.

## Open questions

- **Nextcloud and other apps that want maintenance mode** for the whole backup: without a command after the backup, maintenance mode can only be on during the dump. Either the recipe accepts that the files and the database may differ by a few minutes, or the feature gets a command after the backup as well.
- **InfluxDB and Elasticsearch**: in this list, or later on request.
- **One page or a folder**: past eight or so recipes, a page per database and per app may read better than one long page.

## Done when

- [ ] The user guide page explains dumps and holds the recipes; the configuration guide links to it
- [ ] Recipes for PostgreSQL, MySQL and MariaDB, SQLite, MongoDB and Redis
- [ ] Recipes for Nextcloud, Home Assistant, Immich, Vaultwarden, Paperless-ngx, and Forgejo or Gitea
- [ ] Every recipe has every part, and its backup and restore were tested by hand
- [ ] The guide's current examples are recipes too: SQLite writes under a temporary name, and MariaDB dumps as the app's user instead of root
