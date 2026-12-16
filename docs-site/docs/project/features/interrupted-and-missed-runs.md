---
icon: lucide/alarm-clock-off
---

# Interrupted and missed runs

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../roadmap.md#v060-a-backup-you-can-trust) | Planned | [#52](https://github.com/mark-me/mnemosynce/issues/52) | [Known issues: backups](../known-issues.md#backups), [scheduling](../known-issues.md#scheduling) |

## Why

Two kinds of backup that did not happen leave no trace now:

- **An interrupted run**, stopped by a restart of the server, is not in the history and sends no email: a run is written down when it ends.
- **A missed run**, scheduled while the server was down or starting more than five minutes late, is skipped without a word.

In both cases the dashboard shows the run before as the last one, and you find out only by looking closely.

## What you see

- **An interrupted run** is in the history and in the recent runs as *Interrupted*, with the task and step it was on and when it started. The report email of the next run mentions it.
- **A missed run** shows on the dashboard as a warning: *The backup of 04:00 did not run: the server was not running.* with a **Run now** button. The warning stays until a backup of those tasks ran, or until you dismiss it.

## Rules

- **A run is written to the history when it starts**, as running, and updated when it ends. A run that is still marked running when the server starts was interrupted.
- **A missed run is found when the server starts**: the last time each schedule should have run is compared with the last run of its tasks. Missed runs of the same schedule count as one.
- **A late run** (the scheduler started it more than five minutes late) counts as missed in the same way.
- **Run now** starts the tasks of the missed schedule, as the start button on the dashboard does.
- **Nothing runs on its own** after a restart. A backup at an unexpected moment, during the day, is worse than a warning.

## Not included

- Catching up automatically; see the rule above. It could become an option later.
- A warning for backups that stopped for any other reason; that is [a warning when backups stopped](stale-backup-warning.md).

## Open questions

- Whether the warning also goes by email, or only the next report mentions it.
- What counts as the schedule's last time when its cron expression changed while the server was down.

## Done when

- [ ] A run interrupted by a restart is in the history as interrupted, with its task and step
- [ ] A scheduled run missed while the server was down, or started late, shows as a warning with **Run now**
- [ ] Nothing starts on its own after a restart
- [ ] The two known issues are gone from the [known issues](../known-issues.md) page
