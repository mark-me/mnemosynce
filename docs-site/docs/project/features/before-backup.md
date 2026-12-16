---
icon: lucide/database
---

# A command before the backup

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.5.0](../roadmap.md#v050-databases-and-finding-your-way) | Done: [#74](https://github.com/mark-me/mnemosynce/pull/74), comes with v0.5.0 | [#49](https://github.com/mark-me/mnemosynce/issues/49) | [Configuration: databases](../../user/configuration.md) |

## Why

The files of a running database cannot be copied safely: rsync copies them while the database writes to them, and a restore of such a copy can be damaged. The same goes for anything that keeps changing its files while it runs, such as a mail server's index or a virtual machine's disk. A database can export a consistent copy of itself, a dump, but something has to make that dump right before the backup.

## What you see

A task gets an optional `before_backup` in the configuration: a shell command, such as a `pg_dump` into a folder that the task backs up. Mnemosynce runs it at the start of the task's backup step, and copies once it succeeded. The progress view and the report show it as part of the backup step.

```yaml
- name: AppDatabase
  dir_source: user@dockerhost:/srv/dumps/app
  before_backup: >-
    docker exec app-db pg_dump -U app -Fc app > /srv/dumps/app/app.dump.tmp
    && mv /srv/dumps/app/app.dump.tmp /srv/dumps/app/app.dump
```

## Rules

- **Where it runs.** For a remote source it runs on that host over SSH, as the source's user, with the same keys as the backup. For a local source it runs in a shell where Mnemosynce runs; in the Docker image that is the container, without database tools.
- **How long.** At most `before_backup_timeout` seconds, one hour by default; then it is stopped.
- **When it fails**, by an exit code other than 0 or by running too long, nothing is copied: the backup step fails, and retention and sync are skipped. The report email attaches `<task>_before_backup.log` with the end of the command's output.
- **The command is never logged.** It may hold a host name or path that should not end up in a log or an email; the guide advises against passwords in it at all.
- **Checked when the configuration is saved**: a `before_backup` that is not text, or a timeout that is not a positive number, is refused with a message.

## Not included

- Commands after the backup. A dump stays where it is until the next one replaces it.
- Database tools in the Docker image. A database on the Docker host is reached as a remote source.
- Ready-made dump settings per database. The guide gives examples for PostgreSQL, MySQL and SQLite instead; [recipes for more databases and apps](database-recipes.md) are a feature of their own.

## Open questions

- None left; see the pull request for the review.

## Done when

- [x] A task with `before_backup` runs the command before copying, remotely or locally
- [x] A failing or slow command fails the backup step without copying, and the report attaches its output
- [x] The command does not appear in any log
- [x] The guide explains dumps, with examples, and why the database's own files stay out of the source
