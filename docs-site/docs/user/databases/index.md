---
icon: lucide/chef-hat
---

# Databases and apps

Copying the files of a running database does not give a backup you can rely on: rsync copies them while the database is writing to them, and a restore of such a copy can be damaged. The same goes for anything that keeps changing files while it runs, such as a mail server's index or a virtual machine's disk (see [large files that keep changing](../large-files.md)).

Back up a **dump** instead: a consistent export the database makes of itself. A task's `before_backup` makes the dump right before the backup, and the backup then copies the dump like any other file. For PostgreSQL, MySQL, MariaDB, SQLite, MongoDB and Redis it takes the database and a few names, and Mnemosynce writes the command; see [ready-made dump settings](#ready-made-dump-settings). Otherwise it is a command of your own. The pages in this section are recipes for both: one per database and one per app, each tested with a backup by Mnemosynce and a restore into an empty database or a new install.

## Let Mnemosynce find them {#found-in-the-source}

The [task form](../configuration.md#the-task-form) looks in the source of a task, when you open it and when you change the source. It names each database and app below the source, with what to do about it. The [setup wizard](../setup-wizard.md#step-2-tasks) does the same for your first tasks.

![The source of a task with two databases in it, each with Use this](../../images/screens/task-found-light.webp#only-light){ .screenshot loading=lazy }
![The source of a task with two databases in it, each with Use this](../../images/screens/task-found-dark.webp#only-dark){ .screenshot loading=lazy }

- **Use this** fills in the form: the dump or the command under *Before the backup*, after what is there, and the files to leave out. Look at it, and save the task to keep it.
- **How this works** opens the recipe, which also says how to restore.
- **It recognises** the databases and apps of [the recipes](#the-recipes) by their files. An SQLite database is known by its name, such as `.db` or `.sqlite`, and its first bytes. What the task leaves out or makes a dump of already is not named.
- **It only reads**, takes at most about 10 seconds, and looks 4 folders deep. When it did not see everything, it says so. You can save the task while it looks.
- **The container** is found when the login may use Docker, and with it the name of the database and its user. The passwords in the container's settings are not asked for. Without that right, fill in the container yourself: the dump needs [the right to use Docker](#the-rights-of-the-ssh-user) too.
- **A folder on this server** can only have an SQLite file copied, as Mnemosynce runs in a container of its own, without Docker and database tools. For the others, give the source as a folder on another machine, with a login on this same server: `user@server:/srv/apps`.
- **When the source is the data folder of a database**, there is no place in it for the dump. Make a folder for the dumps and use that as the source.

For Nextcloud, Paperless-ngx and Forgejo there is no *Use this* for the dump: Nextcloud's takes a script on that machine, and the other two back up an export from another folder. The recipes have them.

### In the tasks you have already {#look-in-every-task}

**Look for databases and large files**, on **Settings → Tasks**, looks in the source of every task, one after the other. It names [large files that keep changing](../large-files.md) too. It starts only when you click it.

![The Tasks page after Look for databases and large files, with what was found per task](../../images/screens/tasks-found-light.webp#only-light){ .screenshot loading=lazy }
![The Tasks page after Look for databases and large files, with what was found per task](../../images/screens/tasks-found-dark.webp#only-dark){ .screenshot loading=lazy }

- **Each result shows as it comes.** **See what to do in the task** opens the form of the task, where **Use this** is.
- **A machine that cannot be reached** is named, with the reason, and the other tasks go on.
- **Stop** ends it. What was found until then stays on the page.

## Ready-made dump settings

For the databases the recipes cover, `before_backup` takes the database and its names instead of a command:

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
| `postgres` | `database`; `user` (default: the database's name); `container` for one in Docker | `<database>.dump` |
| `mariadb`, `mysql` | `container` for one in Docker, or `database` for one on the host | `<container>.sql` or `<database>.sql` |
| `sqlite` | `file`: the database file's full path | `dumps/<file name>` |
| `mongodb` | `container`; `database` (without it, every database) | `<database>.archive.gz`, or `<container>.archive.gz` |
| `redis` | `container` | `dump.rdb` |

- **The command is the recipe's**: the same dump with the same options, written to a temporary name and renamed when it completed. The recipe of each database shows it.
- **The dump goes to the folder of `dir_source`**, under the name in the table. `to` sets another name, or a folder within the source when it ends in `/`, such as `to: dumps/`; the folder is made when it is missing.
- **With `container`** the dump runs in that Docker container, with the credentials of the container's own environment. Without it, it runs on the host, with the database's own credentials file: `~/.pgpass` or `~/.my.cnf` of the SSH user. The recipes say what each needs.
- **For `sqlite`** the database file is left out of the backup by itself, with its `-wal` and `-shm` files, when it lies within `dir_source`: only the copy in `dumps/` is backed up. Where `sqlite3` is missing, Python's `sqlite3` makes the copy. When there is no database at `file`, or an empty one, the backup fails and says so.
- **The names** are checked, in the config editor and when a backup starts: a container, database or user is a name of letters, digits, `_`, `.` and `-`.
- **The configuration editor shows the command** each task will run, below the editor, and the command is in the step's log, as it holds no password.
- **`before_backup_timeout`** applies as it does to a command.

### More than one database {#more-than-one}

A source can hold the data of several apps. `before_backup` then takes a list, of databases and commands of your own:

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

- **They run one after the other**, in the order of the list. The first that fails stops the rest, and nothing is backed up. The run history, the report email and the log name the one that failed by its number and its database, such as `before_backup number 2 (sqlite notes.db)`.
- **`before_backup_timeout`** is for all of them together.
- **Each dump needs its own name.** Two databases whose dumps would get the same name in the same folder are refused, as the second would write over the first: give one of them another `to`, such as `to: dumps/recipes/`.
- **In the [task form](../configuration.md#the-task-form)**, *Add another* adds one and *Remove* takes one out.
- **A version before v1.6.0 refuses a list.** To [go back to one](../updating.md#going-back), leave one database or one command, without the dash before it.

### Anything else

For anything else, such as another option, a compressed dump or an app, write the command yourself: the recipe of each database starts from the command the settings write.

## How `before_backup` works

- **Where it runs.** For a remote source (`user@host:/path`) the command runs on that host over SSH, as that user, with the same keys as the backup. For a local source it runs in a shell on the machine running Mnemosynce; in the Docker image that is the container, which has `bash`, `rsync`, `ssh` and Python, but no database tools. A database on the Docker host is therefore best reached as a remote source, `user@dockerhost:/path`.
- **More than one** can run, as [a list](#more-than-one), in the order they are in. When one fails, the rest does not run.
- **When it fails** (an exit code other than 0, or running longer than `before_backup_timeout`), the backup step fails and nothing is copied; retention and sync are skipped. The run history, the Activity page and the report email show the failure, and the email attaches `<task>_before_backup.log` with the end of the command's output. A command you wrote is not logged, as it may hold a password; one written from [dump settings](#ready-made-dump-settings) is.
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
| **Task** | The task's YAML, with [ready-made dump settings](#ready-made-dump-settings) where they exist, and the command they write, to adapt: the container, database and folder names are examples |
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
