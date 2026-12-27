---
icon: lucide/life-buoy
---

# Try a restore

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.11.0](../roadmap.md#v1110) | In progress | [#345](https://github.com/mark-me/mnemosynce/issues/345) | [Check a snapshot](snapshot-check.md), [Restore from the remote store](restore-from-the-remote-store.md), [The settings on the remote store](settings-on-the-remote-store.md), [Recognise a database or an app](recognise-databases.md) |

## Why

A backup is only as good as the restore. The [monthly check](../../user/checking.md) compares the files on both sides, and that says the copies are the same. It does not say that you get them back: that they can be fetched, that they open here with the right content, and that the recovery password still fits. Nor does it say that a database works: one that was damaged before the backup, or copied halfway through a write, is the same on both sides, and just as broken. You find that out on the day you need it.

## What you see

- **On the first night of the month**, after the monthly check, Mnemosynce fetches a few files of each task from the remote store and compares them with the snapshot here. It opens the SQLite databases among the files of the task, and has SQLite check them.
- **The dashboard** says when a restore was last tried and that it worked, or what went wrong.
- **Try a restore now**, on the Snapshots page of a task, does the same at once.
- **The history** has it as a *Trial*, with the files that came back, and each database by name:

> **Vaultwarden** · 20 files came back, all the same as here
>
> `backup.sqlite3` opens and is sound: 25 tables, 4 MB

## Rules

- **It fetches as a real restore does**, the same way as [a restore from the remote store](restore-from-the-remote-store.md), to a temporary folder on this server. It writes nothing at the source, and the folder is removed afterwards.
- **A few files per task, chosen anew each time** from the newest snapshot on the remote store: at most 20, and at most 100 MB together. A large file is passed over while there are smaller ones.
- **Each file is compared with the snapshot here**, by its content. A file that differs, is missing or cannot be read is a failure, and is named.
- **The SQLite databases are tried as well**, see [below](#databases).
- **The copy of the settings is tried as well**, when there is one: it is fetched and opened with the key that is kept here, and what it holds is counted. Nothing in it is used. One without a task in it is a failure too. After a change of the recovery password or of the remote store there is nothing to try until the next copy.
- **It is part of the monthly check**: `monthly_check: false` switches off both. The button works all the same.
- **A failure is told as one of the check is**: by email and with a notification, at once.
- **It waits for a backup** and holds one off, as a check does. It can be stopped.
- **A task without a snapshot on the remote store** says that there is nothing to try yet, and is no failure.

### The SQLite databases {#databases}

Many apps at home keep their data in one SQLite file, such as Vaultwarden and Home Assistant. Mnemosynce can open such a file by itself, without the app, a server or Docker.

- **Which ones**: the copies that a task makes with its [settings for SQLite](../../user/databases/sqlite.md), and the other files in the snapshot that have the name of an SQLite database and begin as one. That covers the copy a command of your own makes, as in the recipe for Vaultwarden.
- **All of them, each time**, next to the 20 files: at most 1 GB per task is fetched, the copies the task makes first and then the smallest. A larger database is taken from the snapshot here, which the monthly check compares with the remote store, and the result says so.
- **Only ever a copy is opened**, in the temporary folder, never the file in the snapshot. Opening a database can change the files next to it, and a file in a snapshot is shared with the earlier ones.
- **A `-wal` file next to it comes along**, as it holds the last changes. Without it the database can open well and miss them. So does a `-journal` file, without which a database that was copied halfway through a write is damaged.
- **It passes** when it opens, SQLite's own `integrity_check` finds nothing, and there is at least one table in it. An empty database is sound to SQLite, and is no backup of anything.
- **It fails** when it is damaged or empty, and is told as a file that differs is. The message names the database and says what to do: for a copy the task made, look at the database of the app itself; for a file that was copied while the app ran, use the [recipe](../../user/databases/index.md), or leave it out when it does not matter.
- **What cannot be tried is no failure**: a database that needs an extension Mnemosynce does not have, a copy of the task that is not in the snapshot yet, or one there is no room for on this server. The result names it and says why.
- **What it does not say**: that everything you expect is in it, or that the app starts with it. The text never promises more than that the database opens and is sound.

## Not included

- Loading a dump of PostgreSQL, MariaDB, MySQL, MongoDB or Redis: that needs a server of the right version to load it into. It is among the [ideas](../ideas.md#restoring).
- Trying whether an app starts with its files, or whether its files and its database belong together.
- Repairing a database.
- A trial from the local store, as that is what the files are compared with. Only a database that is too large to fetch comes from there.
- A setting for the number of files.

## Done when

- [ ] A trial fetches files of each task over SSH and from a folder on this server, compares them, and leaves nothing behind, also after a restart
- [ ] A file that is damaged, missing or not readable on the remote store is found and named, with a test
- [ ] An SQLite database that is sound passes, and one that is damaged or empty is found and named, over SSH and from a folder on this server, with a test for each
- [ ] A database with a `-wal` file is tried with the changes in it, and the snapshot is the same afterwards, with a test
- [ ] A database that is too large to fetch is tried from the snapshot here, and one that cannot be tried is named with the reason and is no failure
- [ ] A copy of the settings that does not open is found
- [ ] The dashboard and the history show the last trial, and a failure is emailed and notified
- [ ] It never writes at a source, with a test
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
