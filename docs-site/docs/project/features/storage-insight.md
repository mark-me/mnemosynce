---
icon: lucide/hard-drive
---

# Where the space goes

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.8.0](../changelog.md#v080) | Released in v0.8.0: [#125](https://github.com/mark-me/mnemosynce/pull/125), [#126](https://github.com/mark-me/mnemosynce/pull/126), [#127](https://github.com/mark-me/mnemosynce/pull/127) | [#58](https://github.com/mark-me/mnemosynce/issues/58) | [Restoring: the snapshot layout](../../user/restoring.md#understanding-the-snapshot-layout) |

## Why

Snapshots share every unchanged file through hard links. A folder of thirty snapshots looks like thirty full copies, while an unchanged file is on the disk once. Adding up the folder sizes, as a file manager or a plain `du` per folder does, gives a number many times too large, so it is hard to tell how much a task really takes, what a snapshot costs, and when the disk will be full.

## What you see

**On the dashboard**, a storage card for the local store and one for the remote store: used and free space, and at the current pace about how long until it is full.

**In the task table**, per task the space it really takes, and on hover the size its snapshots would take as full copies.

**On a page per task**, its snapshots, newest first:

| Snapshot | Added | Freed when deleted | Kept by |
| -------- | ----: | -----------------: | ------- |
| 2026-12-16 | 1.2 GB | 1.2 GB | daily |
| 2026-12-15 | 340 MB | 120 MB | daily |
| 2026-12-01 | 2.8 GB | 900 MB | monthly |

- **Added**: the files that were new or changed since the snapshot before, the space that backup took.
- **Freed when deleted**: the files no other snapshot holds.
- **Kept by**: the retention rule that keeps it.

The same figures for the remote store, as far as they can be read there.

## Rules

- **A file on the disk counts once**, however many snapshots link to it. This is what the disk really uses.
- **Added** is counted per snapshot in date order, oldest first: a file already counted for an earlier snapshot is not counted again. This is what `du` does when it is given every snapshot in one call.
- **Freed when deleted** counts the files with one link: they are in that snapshot only.
- **Counted after each backup**, for the new snapshot and the task's totals, and kept in the run history. The pages only read what was counted, as counting the files of a large task takes a while.
- **After retention** the totals are counted again, as deleting a snapshot changes what the others hold alone.
- **Free space** is that of the file system the store is on, which other data may share.
- **On the remote store** the counting runs over SSH with the tools that are there (`df`, `du`, `find`, `ls`). When they are missing or give an error, the page shows what it could not count, and the backup is not affected.
- **The warning** before the store is full goes out as the [warnings for backups that stopped](stale-backup-warning.md) do, when it would be full within a set number of days, `store_warning_days`, two weeks by default.
- **The pace** is a straight line through the free space of the last 30 days of counts, so the space retention frees now and then counts; with less than two days of counts there is no pace yet.

## Not included

- Deleting a snapshot from the page; retention decides that.
- Making snapshots smaller, such as compression or deduplication across tasks: see [what not to add](../roadmap.md#what-not-to-add).

## Decisions

- **The counting is a step of its own**, *space*, after the sync, with its own badge in the progress view. It runs when the backup made a snapshot, and does not change whether the task succeeded: a count that fails is shown, not reported as a failed backup.
- **Freed when deleted follows the disk's link count**: a file also linked from anywhere else, such as from another task's folder, would stay on the disk, so it is not counted as freed.
- **Built in three parts**: the local store with the task's page and the task table; then the dashboard's storage card, the pace and the warning; then the remote store.
- **The remote store is counted after a sync that succeeded**, in the same space step, with a POSIX `sh` script sent over SSH that uses `df`, `du`, `find` and `ls`, so it needs nothing installed on the remote server; a remote store on a local path is counted as the local store is. When the sync did not succeed, the last figures stay. What it could not count goes with the count and is shown, never as a failure.
- **Freed on the remote store counts the files with one link**, as `find -links 1` gives them: the same as the local count, except for a file linked twice within one snapshot, which only a source with its own hard links has.
- **The remote store has its own card, pace and warning**, with the same `store_warning_days`, and its warning is kept and emailed apart from the local store's.

## Done when

- [x] The real space per task and the size as full copies are shown, and match `du` over the task's folder
- [x] Every snapshot shows what it added and what deleting it would free
- [x] The dashboard shows used and free space and about when the store is full, with a warning ahead of it
- [x] The figures for the remote store are shown, or why they could not be counted
- [x] A backup takes no longer than before, except for the counting after it, which the progress view shows
