---
icon: lucide/layers
---

# More than one dump for a task

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.6.0](../changelog.md#v160) | Released in v1.6.0: [#329](https://github.com/mark-me/mnemosynce/pull/329) | [#322](https://github.com/mark-me/mnemosynce/issues/322) | [Ready-made dump settings](dump-settings.md), [A command before the backup](before-backup.md), [Recognise a database or an app](recognise-databases.md) |

## Why

A source often holds more than one database: a folder with the data of several apps, or an app with a PostgreSQL database and an SQLite file. A task's `before_backup` takes one dump or one command. For two databases you now write the commands yourself, one after the other, or split the folder over several tasks.

## What you see

`before_backup` can be a list, of dump settings and commands:

```yaml
- name: Apps
  dir_source: user@server:/srv/apps/
  excludes:
    - /shop/db/
  before_backup:
    - postgres:
        container: shop-db
        database: shop
        to: dumps/
    - sqlite:
        file: /srv/apps/notes/notes.db
```

- **The task form** shows each one, with *Add another* and *Remove*.
- **The configuration editor** shows the command of each, below the editor, as it does for one.

## Rules

- **What works now stays the same**: a command, or one database with its settings, without a list. The form writes a list only when there is more than one; a list of one that is in the file stays.
- **They run one after the other**, in the order of the list. The first that fails stops the rest, and nothing is backed up, as for one now.
- **What failed is named**: the history, the report email and the log say which one it was, by its database or its number in the list.
- **`before_backup_timeout`** is for all of them together, so it keeps its meaning.
- **Two dumps with the same file name in the same folder are refused**, as the second would write over the first; so is a dump that would go over the database file of another. The message says to set `to`.
- **Every SQLite file in the list is left out of the backup by itself**, as the one file is now.
- **What a command of your own printed is logged, and the command is not**, as now: also next to dump settings, whose commands are.
- **An empty list is refused**, as an empty command is.
- **A version before v1.6.0 refuses a list.** The guide says so, for whoever goes back.

## Not included

- Dumps at the same time.
- A time limit for each one.
- A command after the backup.

## Done when

- [x] A list of settings and commands runs in order, over SSH and on this machine, and stops at the first that fails
- [x] The history, the email and the log say which one failed
- [x] A command or one database without a list works as before, with the data of earlier releases
- [x] The task form adds, changes and removes them, and keeps the comments in the file
- [x] The guide describes the list, in the app too, and the web UI has it in Dutch
