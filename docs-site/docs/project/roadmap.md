---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small:

- **Snapshots stay plain folders.** A file is restored with `cp` from a dated folder, without Mnemosynce, its database or a special tool. No own archive format, chunk store or deduplication engine, as restic or Borg have: hard links already keep unchanged files once.
- **Nothing of its own on the machines that are backed up.** A remote source needs an SSH server and rsync, and nothing more: no agent, no service, no open port besides SSH.
- **One administrator, no accounts.** The web UI is for the person who runs the server, not a multi-user service.
- **No cloud service in between.** The remote store is a machine you reach over SSH, not an account with a provider.

A plan that clashes with one of these reconsiders the principle first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands.

### 🗄️ v0.5.0 · Databases and finding your way

- ✅ The web UI shows the version that is running, linked to its release notes
- ✅ Context help: every page links to the documentation about it, and so do the fields that need explaining
- ✅ The security scan checks the git history for committed secrets with gitleaks
- A command that runs before a task's backup, on the source machine or on the server, such as a database dump, so a database is backed up as a consistent file instead of as files that change while rsync copies them. In review in [#74](https://github.com/mark-me/mnemosynce/pull/74) · [Design](features/before-backup.md) · [#49](https://github.com/mark-me/mnemosynce/issues/49)
- ✅ The dashboard shows a backup that is running: which task, as task 2 of 4 in a run of all tasks, the step it is in, and how far along it is, with about how long is left. It keeps itself up to date, links to the progress view for the details, and marks the task in the table as running and the tasks after it as waiting. On every page, a dot next to **Progress** in the navbar shows that a backup is running · [Design](features/running-backup.md) · [#50](https://github.com/mark-me/mnemosynce/issues/50)

### 🛡️ v0.6.0 · A backup you can trust

The fixes for the [known issues](known-issues.md) in backups, snapshots and schedules:

- A snapshot is written under a temporary name and gets its date only when the backup completed, so a backup that is stopped halfway never looks like a complete snapshot, and a failed retry never removes a snapshot that was complete · [Design](features/reliable-snapshots.md) · [#51](https://github.com/mark-me/mnemosynce/issues/51)
- Snapshots made with rsync's `--link-dest` instead of a hard-linked copy, so a change to a file's permissions or owner no longer reaches the earlier snapshots · [Design](features/reliable-snapshots.md) · [#51](https://github.com/mark-me/mnemosynce/issues/51)
- A run that was interrupted by a restart is recorded in the history as interrupted, and reported · [Design](features/interrupted-and-missed-runs.md) · [#52](https://github.com/mark-me/mnemosynce/issues/52)
- Every scheduled run that did not start, because the server was down or because it was more than five minutes late, is reported, with the option to run it right away · [Design](features/interrupted-and-missed-runs.md) · [#52](https://github.com/mark-me/mnemosynce/issues/52)
- Hosts that do not answer ping can be backed up: the connection test, the backup and the sync try SSH, and SSH decides · [Design](features/hosts-without-ping.md) · [#53](https://github.com/mark-me/mnemosynce/issues/53)
- Recipes for backing up databases and apps: PostgreSQL, MySQL and MariaDB, SQLite, MongoDB and Redis, and Nextcloud, Home Assistant, Immich, Vaultwarden, Paperless-ngx and Forgejo, each with how to restore it, and tested by hand · [Design](features/database-recipes.md) · [#71](https://github.com/mark-me/mnemosynce/issues/71)
- A decision on the time zone of schedules: UTC as now, or the server's own time zone, with what changes for existing schedules · [Design](features/schedule-time-zone.md) · [#54](https://github.com/mark-me/mnemosynce/issues/54)

### 📬 v0.7.0 · Hearing about problems

- Email through any SMTP server, not only Gmail · [Design](features/email-reports.md) · [#55](https://github.com/mark-me/mnemosynce/issues/55)
- A warning when a task has had no successful backup for a number of days, whatever the reason, the strongest guard against a backup that silently stopped · [Design](features/stale-backup-warning.md) · [#56](https://github.com/mark-me/mnemosynce/issues/56)
- The choice to be emailed only when something failed, or in a weekly summary instead of after every run · [Design](features/email-reports.md) · [#55](https://github.com/mark-me/mnemosynce/issues/55)
- The web UI's styles, icons and editor served by Mnemosynce itself, so the UI works on a network without internet · [Design](features/offline-web-ui.md) · [#57](https://github.com/mark-me/mnemosynce/issues/57)

### 📊 v0.8.0 · Where the space goes

Snapshots share every unchanged file through hard links, so a folder of snapshots looks far bigger than the space it takes: each snapshot seems to be a full copy, while a file that did not change is on the disk once. These show the real space ([design](features/storage-insight.md), [#58](https://github.com/mark-me/mnemosynce/issues/58)):

- Per task, the space its snapshots really take on the disk, counting a shared file once, next to the size they would take as full copies, so you see what the hard links save
- Per snapshot, what it added (the files that were new or changed since the snapshot before) and what deleting it would free (the files no other snapshot holds), so it is clear what retention keeps and what it costs
- The free space on the local store, and how fast the tasks fill it, with a warning before it runs out
- The same for the remote store, as far as it can be read over SSH
- Counted after each backup and kept with the run, not on every visit to the page: counting the files of a large task takes a while

### 🎉 v1.0.0 · Stable

From 1.0 on, an update does not break what you have: the configuration file, the layout of the data folder and of the snapshots, and the environment variables stay as they are, and change only in a new major version ([design](features/stability-promise.md), [#59](https://github.com/mark-me/mnemosynce/issues/59)).

- A test that upgrades the data of the previous release (configuration, schedule, setup state, run history) and checks that every task still runs
- The guides checked against the app: everything they describe works as described
- A page for self-hosters on what stays stable, and what a major version may change

## 💡 Ideas

Ideas that are not planned in a release yet, such as restoring files from the web UI, are on the [ideas](ideas.md) page.
