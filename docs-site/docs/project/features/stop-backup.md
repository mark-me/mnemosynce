---
icon: lucide/circle-stop
---

# Stop a running backup

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.1.0](../changelog.md#v110) | Released in v1.1.0: [#203](https://github.com/mark-me/mnemosynce/pull/203) | [#190](https://github.com/mark-me/mnemosynce/issues/190) | [A running backup](running-backup.md), [Snapshots you can trust](reliable-snapshots.md), [Interrupted and missed runs](interrupted-and-missed-runs.md) |

## Why

A backup that was started by mistake, or that fills the line while it is needed for something else, can only be ended by stopping the container. That ends the web UI too, and the run is then reported as interrupted, as if something went wrong. A check of a snapshot has a **Stop** button; a backup has none.

## What you see

- **Stop** on the progress view while a backup runs, and on the card of the running backup on the dashboard. It asks for confirmation, and says what happens to the task that is running and to the tasks after it.
- **Stopping…** until the step has ended.
- In the history, the run as **Stopped**, with the step it was on. Not as failed, and not as interrupted.

## Rules

- **Stop ends the whole run**: the task that is running, and the tasks waiting after it in the same run. A task that finished before it stays as it was.
- **During the backup step** the unfinished snapshot is removed. The snapshots that were there stay as they are.
- **During the retention step** the step finishes first, so no snapshot is left half removed. The run stops after it.
- **During the sync** the transfer ends. The snapshot stays in the local store, and an unfinished one on the remote store is never taken for a complete one; the next sync sends it.
- **While the space is counted** the counting ends. The backup was done, so the run is stored as the run it was.
- **A stopped run is not a success**: it does not count for the [warning when backups stopped](stale-backup-warning.md), so that warning still comes when no other run follows.
- **The schedule is not changed**: the next scheduled run starts as planned.
- **Only a run of the web app** can be stopped here, scheduled or started by hand; one from the command line is stopped there.

## Not included

- Pausing a backup and going on later.
- Stopping one task and going on with the next.
- Stopping a restore: it can leave a folder half replaced.

## Decisions

- **No report is emailed for a stopped run**: whoever stopped it knows. It is in the history. A task that failed before the stop, in the same run, is still reported.
- **A command before the backup that runs on a remote source may finish there**: only the SSH connection to it is ended, as when it takes longer than its limit. Ending it for certain would take a process of Mnemosynce's on that machine ([D2](../decisions.md#d2)). A command on the server itself is ended.
- **Stopped runs are left out of the success rate**, and have a number of their own.

## Done when

- [x] A running backup can be stopped from the progress view and the dashboard, in every step
- [x] After a stop in any step, every snapshot in both stores is whole, and the next run succeeds
- [x] The run shows as stopped in the history, and not as failed or interrupted
- [x] The stopped run does not count as a successful backup
- [x] The monitoring guide describes it
