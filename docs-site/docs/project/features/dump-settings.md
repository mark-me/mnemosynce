---
icon: lucide/database
---

# Ready-made dump settings

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.10.0](../changelog.md#v0100) | Released in v0.10.0: [#140](https://github.com/mark-me/mnemosynce/pull/140) | [#106](https://github.com/mark-me/mnemosynce/issues/106) | [Ready-made dump settings](../../user/databases/index.md#ready-made-dump-settings), [A command before the backup](before-backup.md) |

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

| Database | Settings | The dump |
| -------- | -------- | -------- |
| `postgres` | `database`, `user` (default: the database's name), `container` | `<database>.dump` |
| `mariadb`, `mysql` | `container`, or `database` for a database on the host | `<container>.sql` or `<database>.sql` |
| `sqlite` | `file`: the database file | `dumps/<file name>` |
| `mongodb` | `container`, `database` (without it, every database) | `<database>.archive.gz` or `<container>.archive.gz` |
| `redis` | `container` | `dump.rdb` |

A command, as now, keeps working: `before_backup` is either a command or one of these.

## Rules

- **The command is the recipe's**: the same dump, the same options, the same tested way of reaching the password, written to a temporary name and renamed when it completed.
- **The dump goes to the folder of `dir_source`**, named as in the table; `to` sets another name, or a folder within the source when it ends in `/`, which is made when it is missing.
- **With `container`** the dump runs in that Docker container, with the credentials of the container's own environment, as the recipes do; without it, on the host, with the database's own credentials file.
- **For `sqlite`** the database file is left out of the backup by itself, with its `-wal` and `-shm` files, when it lies within `dir_source`: only the dump is copied. The copy goes to `dumps/`, so it never lands on the database file; a `to` that would is refused. Where `sqlite3` is missing, Python's `sqlite3` makes it, as the recipe's second command does.
- **The names are checked**: a container, database or user is a name of letters, digits, `_`, `.` and `-`, so nothing in it reaches the shell; paths are quoted.
- **The config editor checks** the names as it checks the rest, and shows the command that will run, so it is clear what happens.
- **The command is written to the step's log**, as it holds no password; a command written by hand still is not.
- **`before_backup_timeout`** applies as it does to a command.

## Decisions

- **A dump in a container named after the container**, for MariaDB, MySQL and MongoDB without `database`: the database's name is in the container's environment, which Mnemosynce does not read.
- **Redis keeps `dump.rdb`**, the name a restore needs in the data folder.
- **SQLite's copy goes to `dumps/`**, as in the recipe: next to the database it would have the same name.
- **Python when `sqlite3` is missing**: the recipe's second command, so a host without the tool, such as the Docker image for a local source, works too.

## Not included

- The apps of the recipes, such as Nextcloud or Immich: each needs a few steps of its own, and keeps its recipe.
- Databases without a recipe.
- Restoring a dump from the web UI: the recipes say how.

## Done when

- [x] Each database in the table makes the recipe's dump from its settings, tested by a backup and a restore as the recipes were
- [x] A command still works as before
- [x] The config editor checks the settings and shows the command
- [x] The recipes show the ready-made settings first, with the command as the way to adapt it
