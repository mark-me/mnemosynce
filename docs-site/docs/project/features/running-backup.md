---
icon: lucide/activity
---

# A running backup on the dashboard

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.5.0](../roadmap.md#v050-databases-and-finding-your-way) | Done: [#46](https://github.com/mark-me/mnemosynce/pull/46), comes with v0.5.0 | [#50](https://github.com/mark-me/mnemosynce/issues/50) | [Monitoring](../../user/monitoring.md) |

## Why

The dashboard is the page you open first, but it showed nothing of a backup that was running: whether one was, which task, and how far it was. That was only on the progress view, which you had to know to open.

## What you see

While a backup runs, scheduled or started by hand:

- **A card at the top of the dashboard** with the task and its place in a run of all tasks (*home · task 2 of 3*), when the run started, the steps of the task, and how far the current step is: the backup against how long it usually takes, with about how long is left; the sync in snapshots sent (*snapshot 2 of 3*). **Details** opens the progress view.
- **In the task table** the running task is marked *Running* with its step, the tasks after it *Waiting*, and the start buttons are off.
- **On every page** a dot next to **Progress** in the navbar.

When the run ends, the card says *Backup finished* or *Backup failed* with the tasks that failed, and the summary, the task table and the recent runs show the new runs without reloading the page.

## Rules

- **Up to date without a reload**: every 2 seconds while a backup runs, every 15 seconds otherwise, so a scheduled run shows up within a quarter of a minute; not while the tab is in the background.
- **A failed task fails the run.** A run goes on after a task that failed and ends without an error, so the result of each task decides; the progress view follows the same rule.
- **The steps after a run of several tasks are not shown**: they would be those of the last task only. The result names the tasks that failed instead.
- **No other page waits for it**: the dashboard does not hold a live connection open, so a tab left open does not take a server thread.

## Not included

- The log; that stays on the progress view.
- Stopping a running backup; see the [ideas](../ideas.md).

## Open questions

- None left; see the pull request for the review.

## Done when

- [x] The card shows task, place in the run, steps and progress, and keeps itself up to date
- [x] The task table marks the running and waiting tasks and turns off the start buttons
- [x] The card shows how the run ended, and the dashboard shows the new runs without a reload
- [x] The navbar's dot shows a running backup on every page
- [x] The progress view shows *Failed* when a task failed
