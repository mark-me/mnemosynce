---
icon: lucide/trending-up
---

# A backup that suddenly grows

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.13.0](../roadmap.md#v1130) | Planned | [#452](https://github.com/mark-me/mnemosynce/issues/452) | [Where the space goes](storage-insight.md), [Large files that keep changing](large-changing-files.md), [An alarm for unusual changes](unusual-changes.md) |

## Why

An app starts to write a cache in a folder that is backed up, or somebody puts a disk image between the documents. That night the backup adds 180 GB where it is 2 GB on other nights. Nothing says so. The warning for a store that gets full comes once the pace of the whole store says so, and does not name the task or the folder. By then the files are in several snapshots.

## What you see

After such a backup, an email and a notification, and a line on the dashboard:

> **Documents: this backup added 180 GB, where 2 GB is usual.** Most of it is in `app/cache/`.
>
> **Where the space goes** · **Leave a folder out** · **Close**

- **Where the space goes** opens the space page of the task.
- **Leave a folder out** opens the task form. It says that the snapshots there are keep the files until the retention removes them.
- **Close** takes the line away. So does the next backup that adds what is usual.

## Rules

- **What is usual** is the middle value of what the last 14 snapshots of the task added. Mnemosynce keeps those numbers already, so it works from the first backup after an update.
- **It tells you when a backup added at least 10 times what is usual, and at least 10 GB.** The first five snapshots of a task give no message, as nothing is usual yet.
- **It is a message, not an alarm**: it comes once per backup and is not repeated. The backup, the sync and the retention go on. Holding back the retention would only fill the store faster.
- **It names the folder** where most of the new files are, at most 3 folders deep. That is noted while the space is counted, so the snapshot is not gone through a second time.
- **A folder that was renamed counts as new**, as its files do take the space again. The message then says that the same files are in the snapshot before.
- **It is switched off per task** with the same setting as [the alarm for files that are gone](unusual-changes.md).
- **A count that failed gives no message**, as there is nothing to compare.

## Not included

- Stopping a backup that gets too large while it runs.
- A growth that is slow but steady: the [warning for a store that gets full](storage-insight.md) is there for that.
- Numbers of your own for when it tells you.
- Removing files from the snapshots there are.

## Open questions

- Whether 10 times and 10 GB are the right limits. They are tried on the history of real tasks while it is built.

## Done when

- [ ] A backup that adds far more than usual is told by email and with a notification, once, with the folder; a new task and a normal busy day are not, with a test for each
- [ ] The dashboard and the report show it, and the line goes with **Close** and with the next usual backup
- [ ] The backup, the sync and the retention are the same with and without the message
- [ ] The snapshot is not gone through a second time, and counting takes no noticeably longer
- [ ] It can be switched off per task, and works with the numbers from before the update
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
