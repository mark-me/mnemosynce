---
icon: lucide/hourglass
---

# A warning when backups stopped

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.7.0](../changelog.md#v070) | Released in v0.7.0: [#119](https://github.com/mark-me/mnemosynce/pull/119) | [#56](https://github.com/mark-me/mnemosynce/issues/56) | [Monitoring](../../user/monitoring.md) |

## Why

A backup can stop in many ways: a schedule that was switched off by mistake, a task that fails every night while nobody reads the reports, a server that is down, a disk that is full. Each has its own warning, or none. One check catches them all: how long ago was the last successful backup of each task?

## What you see

- **On the dashboard**, a task without a successful backup for longer than its limit is marked *No backup for 3 days* in red in the task table, and the summary says how many tasks are late.
- **By email**, once when a task goes over its limit, again every three days while it stays over, also when no run happens at all to send a report, and once more when a backup succeeds again.

## Rules

- **The limit is per task**: by default a little more than its schedule (a daily task: two days; a weekly task: eight days), or set by hand, such as `stale_after_days: 3` in the task.
- **A task without a schedule** has no limit unless one is set by hand; it is started by hand on purpose. A schedule that is switched off keeps its limit, so a schedule switched off by mistake warns.
- **Successful means the whole task**: backup, retention and sync. A task whose backup succeeds but whose sync fails every night is late too, and its mark says why: *No copy on the remote store for 3 days*.
- **The check runs on its own**, every hour, not only after a run, so a server on which nothing runs any more still warns, as long as Mnemosynce itself runs.
- **The email** goes to `email_report` and `email_admin`, through the [mail server that is set](email-reports.md), whatever `email_when` says.
- **The days count from the end** of the last successful run; a task that never succeeded counts from its first run, or from when it was first watched.

## Not included

- A warning from outside, for when the whole server is down; that needs something else to watch it, such as the [health check](health-check.md).

## Decisions

- **A failing sync makes a task late**, with the reason in the mark, instead of a warning of its own.
- **The email is repeated every three days** while a task stays late, and one more says when it is back.

## Done when

- [x] A task over its limit is marked on the dashboard and counted in the summary
- [x] An email goes out when a task goes over its limit, also without any run
- [x] The default limit follows the schedule, and a limit per task can be set
- [x] The monitoring guide describes it
