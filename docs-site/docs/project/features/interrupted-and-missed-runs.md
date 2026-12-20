---
icon: lucide/alarm-clock-off
---

# Interrupted and missed runs

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../changelog.md#v060) | Released in v0.6.0: [#88](https://github.com/mark-me/mnemosynce/pull/88) | [#52](https://github.com/mark-me/mnemosynce/issues/52) | [Known issues: backups](../known-issues.md#backups), [scheduling](../known-issues.md#scheduling) |

## Why

Two kinds of backup that did not happen leave no trace now:

- **An interrupted run**, stopped by a restart of the server, is not in the history and sends no email: a run is written down when it ends.
- **A missed run**, scheduled while the server was down or starting more than five minutes late, is skipped without a word.

In both cases the dashboard shows the run before as the last one, and you find out only by looking closely.

## What you see

- **An interrupted run** is in the history and in the recent runs as *Interrupted*, with the task and step it was on and when it started. The report email of the next run mentions it.
- **A missed run** shows on the dashboard as a warning: *The backup of 04:00 did not run: the server was not running.* with a **Run now** button. The warning stays until a backup of those tasks ran, or until you dismiss it. The report email of the next run mentions it too.

## Rules

- **A run is written down when it starts**, as running, and updated as each step starts and ends. A run that is still marked running when the server starts, and that no other process is running, was interrupted.
- **A missed run is found when the server starts.** While it runs, Mnemosynce writes the time down every minute; at the next start, the last time written is when the server went down. A task whose schedule should have started it between then and now, and that did not start since, missed a run. Missed runs of the same schedule count as one: the last.
- **The schedule as it is now counts**, also when it was changed while the server was down.
- **The first start after the update finds no missed runs**: there is no time written down yet.
- **A late run** (the scheduler would have started it more than five minutes late) counts as missed in the same way.
- **The next report mentions each interrupted and missed run once**, in a section of its own, and its subject says how many. There is no email of its own.
- **Run now** starts the tasks of the missed schedule, as the start button on the dashboard does.
- **Nothing runs on its own** after a restart. A backup at an unexpected moment, during the day, is worse than a warning.

## Not included

- Catching up automatically; see the rule above. It could become an option later.
- A warning for backups that stopped for any other reason; that is [a warning when backups stopped](stale-backup-warning.md).

## Done when

- [x] A run interrupted by a restart is in the history as interrupted, with its task and step
- [x] A scheduled run missed while the server was down, or started late, shows as a warning with **Run now**
- [x] Nothing starts on its own after a restart
- [x] The two known issues are gone from the [known issues](../known-issues.md) page
