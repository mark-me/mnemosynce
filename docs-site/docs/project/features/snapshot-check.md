---
icon: lucide/shield-check
---

# Check a snapshot

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.10.0](../roadmap.md#v0100) | Planned | [#105](https://github.com/mark-me/mnemosynce/issues/105) | [Snapshots you can trust](reliable-snapshots.md), [Restoring files](../../user/restoring.md) |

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
- **Reading costs time and disk, not much network**: each side reads its own files and only checksums travel. A check of a large task runs long, so it is one at a time with the backups, as a run, and can be stopped like one.
- **The monthly check** runs on the first night of the month, at a time no backup is scheduled, and waits when a backup runs. It can be switched off in the configuration.

## Not included

- Repairing a damaged file; the report says which copy is good, and [restoring](../../user/restoring.md) does the rest.
- Checking a database dump by loading it; the [recipes](../../user/databases/index.md) have a check for each.

## Decisions

- **By hand and monthly**: any snapshot can be checked by hand, and the newest snapshot of each task is checked against the remote store every month by itself.

## Done when

- [ ] A snapshot can be checked against the remote store and against the source, with each difference reported by path
- [ ] Against the source, a damaged file is told apart from a file that changed since the backup
- [ ] The monthly check runs by itself, can be switched off, and never at the same time as a backup
- [ ] A difference sends an email, and every check is in the run history
- [ ] The restoring guide describes it
