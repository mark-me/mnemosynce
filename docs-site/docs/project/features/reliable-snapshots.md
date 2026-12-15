---
icon: lucide/shield-check
---

# Snapshots you can trust

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../roadmap.md#v060-a-backup-you-can-trust) | Planned | [#51](https://github.com/mark-me/mnemosynce/issues/51) | [Known issues: backups and snapshots](../known-issues.md#backups) |

## Why

A snapshot with a date is taken to be a complete backup of that day, but three things break that now:

- A backup that is stopped halfway, by a restart of the server or the container, leaves a half-updated snapshot under its normal date.
- When rsync fails on a second run on the same day, the snapshot the first run completed is removed, and the next sync removes it from the remote store too.
- A change to only the permissions or owner of a file reaches the earlier snapshots, as they share the file through a hard link.

## What you see

Nothing new on a normal day: snapshots are dated folders as before, and a restore is still a copy from one. The difference is that every dated folder is complete. A backup that did not complete leaves no dated folder, the run history says it failed, and the snapshot of the day before is still the newest.

## Rules

- **A backup writes to a folder of its own**, with a name that is not a date and that retention, the sync and a restore leave alone, such as `.in-progress-2026-12-16`. Only when rsync completed is it renamed to the date.
- **A second run on the same day** writes a new folder too, and replaces the day's snapshot only when it completed. A failure leaves the complete one as it was.
- **A folder left over** by a backup that was stopped is removed at the start of the next backup of that task, and the log says so.
- **Unchanged files are still hard links**, now made by rsync's `--link-dest` against the newest complete snapshot. A file whose permissions or owner changed gets a copy of its own, so the earlier snapshots keep theirs.
- **Existing snapshots stay as they are.** The change applies from the first backup after the update.

## Not included

- Repairing a half-updated snapshot that an earlier version left behind; the guide explains how to recognise one by its date and the run history.
- A check of the content of a snapshot against the source; see the [ideas](../ideas.md).

## Open questions

- The name of the folder in progress, and whether the sync should skip anything that is not a date (it does already: it only sends dated folders).
- How much more space `--link-dest` takes than a hard-linked copy, for a file whose permissions change on every run.

## Done when

- [ ] A backup that is stopped halfway leaves no dated folder, and the next backup removes what it left
- [ ] A failed second run on a day leaves the complete snapshot of that day, locally and on the remote store
- [ ] A change of permissions or owner shows only in the snapshots made after it
- [ ] The known issues for these three cases are gone from the [known issues](../known-issues.md) page
- [ ] The restore guide describes the folder in progress
