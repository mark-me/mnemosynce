---
icon: lucide/shield-check
---

# Check a snapshot

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.10.0](../changelog.md#v0100) | Released in v0.10.0: [#141](https://github.com/mark-me/mnemosynce/pull/141) | [#105](https://github.com/mark-me/mnemosynce/issues/105) | [Snapshots you can trust](reliable-snapshots.md), [Checking a snapshot](../../user/restoring.md#checking-a-snapshot) |

## Why

A successful run says a backup was written, not that it can be read back. A disk can lose a bit years later, a remote store can be half full, a file can be damaged on the way. That shows only when the file is needed. Reading every file again and comparing it with another copy finds it before then.

## What you see

- **Check**, next to each snapshot on the Snapshots page, with a choice:
    - **against the remote store**: the same snapshot on the remote store, file by file;
    - **against the source**: the snapshot against the source as it is now.
- **Progress** as for a backup, and the result in the run history, as a check: the number of files and bytes read, and each difference, by path.
- **A monthly check** that runs by itself: the newest snapshot of each task against the remote store.
- **An email** when a check finds a difference, to `email_report` and `email_admin`; a check without differences is in the next report or [summary](email-reports.md).

## Rules

- **By checksum**: rsync's `--checksum`, without writing anything (`--dry-run`): both sides read every file and compare its checksum, so content that differs is found also when size and time are the same. Nothing is repaired.
- **Against the remote store** every difference is a fault: a file missing, extra or different on one side. A snapshot that was not synced yet is not checked, and says so.
- **Against the source**, a file changed after the backup differs, as it should. The check separates the two: a file whose size and time are those of the snapshot but whose content differs is reported as **damaged**, the others as **changed since the backup**, which is not a fault.
- **Reading costs time and disk, not much network**: each side reads its own files and only checksums travel. A check of a large task runs long, so it is one at a time with the backups, as a run, and can be stopped.
- **The monthly check** runs on the first night of the month, at a time no backup is scheduled, and waits when a backup runs. It can be switched off in the configuration.

## Not included

- Repairing a damaged file; the check names each file, and [restoring](../../user/restoring.md) puts a good copy back. Which copy is the good one a checksum cannot say: both sides only differ.
- Checking a database dump by loading it; the [recipes](../../user/databases/index.md) have a check for each.

## Decisions

- **By hand and monthly**: any snapshot can be checked by hand, and the newest snapshot of each task is checked against the remote store every month by itself.
- **The monthly check takes the newest snapshot that was sent**, not the newest: a snapshot not sent yet has nothing to compare with. A task with none sent gets its newest checked, which says so and is emailed.
- **At the first free hour from 01:00 to 05:00**: the first whole hour of the first night at which no enabled schedule fires, else 01:00, where it waits for the backup.
- **Only a check can be stopped**: the progress view offers **Stop** while a check runs; a backup or a restore keeps running to its end as before. Stopping a monthly check stops the tasks after it too.
- **What is emailed at once**: a check that found a fault, and a monthly check that could not be done. A check by hand that could not be done is seen on the screen, and a stopped check was stopped on purpose. Every check is in the next report after a run and in the weekly summary.
- **Against the source with the current `excludes`**: a snapshot does not keep the excludes it was made with; a pattern added since is left out, and a pattern removed since shows files as added.
- **Content, names and links, not rights, owners or times**: rsync with `--checksum` and `-rlDt`. Times differ for every file the source changed, and rights or owners can differ on a remote store by its mount; a difference in them does not make a backup unreadable.
- **The differences listed are capped** at 1,000 per check, faults first, all of them counted, as a damaged disk can give many.

## Done when

- [x] A snapshot can be checked against the remote store and against the source, with each difference reported by path
- [x] Against the source, a damaged file is told apart from a file that changed since the backup
- [x] The monthly check runs by itself, can be switched off, and never at the same time as a backup
- [x] A difference sends an email, and every check is in the run history
- [x] The restoring guide describes it
