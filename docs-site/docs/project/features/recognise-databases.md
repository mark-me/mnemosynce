---
icon: lucide/scan-search
---

# Recognise a database or an app

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.6.0](../changelog.md#v160) | Released in v1.6.0: [#330](https://github.com/mark-me/mnemosynce/pull/330), [#331](https://github.com/mark-me/mnemosynce/pull/331), [#332](https://github.com/mark-me/mnemosynce/pull/332), [#333](https://github.com/mark-me/mnemosynce/pull/333) | [#323](https://github.com/mark-me/mnemosynce/issues/323) | [Databases and apps](../../user/databases/index.md), [Ready-made dump settings](dump-settings.md), [More than one dump for a task](several-dumps.md) |

## Why

The files of a running database, copied by rsync, can be damaged when you restore them. The guide says so and has [a recipe](../../user/databases/index.md) for each common database and app, but only whoever knows about it looks there. A task that copies `/srv/apps` succeeds every night, and shows green, until the day its database is needed. Mnemosynce can see that a database is there, and say what to do while the task is made.

## What you see

Below the source in the task form, once the source is filled in:

> **PostgreSQL in `shop/db/`.** A copy of these files while the database runs may not work after a restore. Mnemosynce can make a dump of it before each backup, and leave the files themselves out.
>
> Container `shop-db` · database `shop` · dump to `dumps/`
>
> **Use this** · How this works

- **Use this** fills in the form: the dump or the command under *Before the backup*, and what to leave out. You see it and can change it. Nothing is saved until you save the task.
- **What it could not find out** stays an empty field to fill in, such as the name of the database.
- **How this works** opens the recipe, which also says how to restore.
- **Nothing found** is one quiet line, which also says when it could not look everywhere.

### What it recognises {#what-it-recognises}

| Found | By | What it proposes |
| ----- | -- | ---------------- |
| PostgreSQL | `PG_VERSION` and `global/pg_control` | A dump; leaves out the data folder |
| MySQL, MariaDB | `ibdata1` and a folder `mysql/`; MariaDB also has `aria_log_control` | A dump; leaves out the data folder |
| MongoDB | `WiredTiger` and `storage.bson` | A dump; leaves out the data folder |
| Redis | `dump.rdb` or `appendonlydir/` | A dump, and says that a Redis used as a cache needs none |
| An SQLite file | Its name, such as `.db` or `.sqlite`, and then the first bytes of the file | A copy; the file is left out by itself |
| Home Assistant | `.HA_VERSION` and `.storage/` | The command and what to leave out, from the recipe |
| Vaultwarden | `db.sqlite3` and `rsa_key.pem` | The command and what to leave out, from the recipe |
| Immich | The `.immich` files in `upload/` and `backups/` | No dump, as Immich makes its own: what to leave out, and a time after Immich's |
| Nextcloud | `occ` and `config/config.php` | What to leave out. The dump takes a script on that machine, so it points to the recipe |
| Paperless-ngx | `media/documents/originals/` | Points to the recipe: it backs up an export, from another folder |
| Forgejo, Gitea | `gitea/conf/app.ini` | Points to the recipe: it backs up an archive the app makes |

### Where it looks {#where-it-looks}

- **The task form**, when you open it for a task and when you change the source, and with *Look again*.
- **The setup wizard**: at the Tasks step for a folder on this server. A folder on another machine cannot be read before its SSH key works, so what is found there shows at the Connections step, once the test has passed, with a link to the task.
- **The Tasks page**, for the tasks you have already: **Look for databases** looks in the source of every task, and names per task what was found, with a link to its form.

## Rules

### Looking

- **It only reads.** Over SSH it uses the login of the task and what every Linux machine has, and installs nothing ([D2](../decisions.md#d2)). It does not open a database, and does not start, stop or change anything.
- **It does not hold you up.** The form works while it looks, and a task can be saved before it is done. It stops after 10 seconds, and looks 4 folders deep, so `/srv/apps` shows a database in `/srv/apps/shop/db/data`. When it did not see everything it says so, with the reason: out of time, or folders it may not read.
- **What the task leaves out is not looked at**, and links are not followed: neither is in the backup.
- **An app goes before its parts.** The SQLite file of Vaultwarden shows as Vaultwarden, not as an SQLite file too.
- **What is arranged already is not proposed**: a database the task makes a dump of, or whose files it leaves out, and the dump itself.
- **At most 10 are shown** per task, and how many more there are.
- **The Tasks page looks only when you click.** It looks in one task after the other, shows each result as it comes, and can be stopped. A machine that cannot be reached is named, and the others go on. A task where nothing was found says so.

### The container

- **It asks Docker which container uses the folder**, when the login may use Docker. Of that container it reads the name, the image, the folders, and the names of the database and its user. The passwords in its settings are not asked for, so they do not cross the network and do not end up in a log.
- **A folder it may not read is recognised by its container**, such as a PostgreSQL folder that belongs to the database's own user.
- **Without Docker, or without the right to use it**, the name of the container stays empty, with a line on what that right means: it is as much as root on that machine.

### The proposal

- **It is a proposal.** Nothing is filled in without a click, and a task is saved as it is when you do not use it.
- **What you have stays.** A command or dump that is there is never replaced: the new one comes after it, as [a second one](several-dumps.md). A line to leave out is added once.
- **It writes what the recipe has**: the commands come from one place in the code, and a test keeps them the same as in the guide.
- **A folder on this server** can only have an SQLite file copied: Mnemosynce runs in a container of its own, without Docker and database tools. For the others it says to give the source as a login on this same server, `user@host:/folder`.
- **When the source is the data folder of the database itself**, there is no place for the dump in it. It then says to make a folder for the dumps and to use that as the source, with a link to the recipe.

## Not included

- Databases and apps without a recipe.
- Making a dump from the form, to try it.
- A script on the machine that is backed up, as Nextcloud's recipe needs: Mnemosynce puts nothing there.
- A database that runs on the machine outside the source: only what a task copies is looked at.
- A warning on the dashboard for a task that copies a database: Mnemosynce would look at every machine by itself, and it would need a way to say that you know.
- Restoring a dump from the web UI, which is on the way to [version 2](../roadmap.md#v200).

## Done when

- [x] Each line of the table is recognised from the files the real app or database makes, over SSH and on this server
- [x] A look at a large or slow source ends in time, and says what it did not see
- [x] No password of a container is asked for, shown or logged, with a test
- [x] *Use this* gives a task whose backup and dump work, tested with a real database and a real app
- [x] The task form and the setup wizard show what was found, with a keyboard and a screen reader too
- [x] The Tasks page looks in every task with one click, also when a machine cannot be reached
- [x] The guide describes it, with screenshots, and the web UI has it in Dutch
