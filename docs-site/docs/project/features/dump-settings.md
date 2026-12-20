---
icon: lucide/database
---

# Ready-made dump settings

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.10.0](../roadmap.md#v0100) | Planned | [#106](https://github.com/mark-me/mnemosynce/issues/106) | [Databases and apps](../../user/databases/index.md), [A command before the backup](before-backup.md) |

## Why

A [recipe](../../user/databases/index.md) gives a `before_backup` command to copy and adapt: a container name in one place, a database in another, a path that has to match `dir_source` twice, a temporary name and a rename. Each copy is a chance for a typo that shows only when the backup fails, or worse, when the dump is needed. For the common databases, Mnemosynce can write the command itself from a few names.

## What you see

`before_backup` takes a database and its names instead of a command:

```yaml
- name: AppDatabase
  dir_source: user@server:/srv/dumps/app/
  before_backup:
    postgres:
      container: app-db
      database: app
```

| Database | Settings |
| -------- | -------- |
| `postgres` | `database`, `user` (default: the database's name), `container` |
| `mariadb`, `mysql` | `container`, or `database` for a database on the host |
| `sqlite` | `file`: the database file |
| `mongodb` | `database`, `container` |
| `redis` | `container` |

A command, as now, keeps working: `before_backup` is either a command or one of these.

## Rules

- **The command is the recipe's**: the same dump, the same options, the same tested way of reaching the password, written to a temporary name and renamed when it completed.
- **The dump goes to the folder of `dir_source`**, named after the database, such as `app.dump` or `app.sql`; `to` sets another name or folder within the source.
- **With `container`** the dump runs in that Docker container, with the credentials of the container's own environment, as the recipes do; without it, on the host, with the database's own credentials file.
- **For `sqlite`** the database file is left out of the backup by itself, with its `-wal` and `-shm` files, when it lies within `dir_source`: only the dump is copied.
- **The config editor checks** the names as it checks the rest, and shows the command that will run, so it is clear what happens.
- **The command is written to the step's log**, as it holds no password; a command written by hand still is not.
- **`before_backup_timeout`** applies as it does to a command.

## Not included

- The apps of the recipes, such as Nextcloud or Immich: each needs a few steps of its own, and keeps its recipe.
- Databases without a recipe.
- Restoring a dump from the web UI: the recipes say how.

## Done when

- [ ] Each database in the table makes the recipe's dump from its settings, tested by a backup and a restore as the recipes were
- [ ] A command still works as before
- [ ] The config editor checks the settings and shows the command
- [ ] The recipes show the ready-made settings first, with the command as the way to adapt it
