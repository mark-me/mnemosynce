---
icon: lucide/heart-pulse
---

# A health check

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.7.0](../changelog.md#v070) | Released in v0.7.0: [#120](https://github.com/mark-me/mnemosynce/pull/120) | [#101](https://github.com/mark-me/mnemosynce/issues/101) | [A warning when backups stopped](stale-backup-warning.md), [Monitoring](../../user/monitoring.md) |

## Why

Mnemosynce warns about a backup that stopped by email, but only while it runs itself. When the container hangs, the server is down or mail does not go out, nothing warns. A health check lets something outside Mnemosynce watch it: Docker, or a monitoring tool such as Uptime Kuma that already watches the other services on the network.

## What you see

Two addresses that answer without logging in:

- **`/health`**: is Mnemosynce running, with its scheduler? For Docker's `HEALTHCHECK`, which the image sets, so `docker ps` shows the container as *healthy* or *unhealthy*.
- **`/health/backups`**: the same, and does every task have a recent successful backup? For a monitoring tool, which then warns through its own channels when a backup stopped.

Each answers `200` with `ok` when all is well and `503` when not, with a short JSON body: the status, and for `/health/backups` the number of tasks and the number that are late.

## Rules

- **Late means what the [warning when backups stopped](stale-backup-warning.md) means**: no successful backup, retention and sync within the task's limit. Both use the same check, so the dashboard, the email and the health check never disagree.
- **Running means** the web app answers and the scheduler runs: it wrote its heartbeat, which it does every minute, in the last three minutes. A backup that is running does not make it unhealthy, however long it takes.
- **Before the setup is finished** `/health` answers `ok` and `/health/backups` answers `503` with the reason, so a monitoring tool does not report a fresh install as fine.
- **No details without a login**: the answer names no task, host or path, only the counts; a config that cannot be read is reported as such, without its error. Whoever can reach the address learns nothing about the machines that are backed up.
- **No login and no CSRF**, and it is cheap: it reads what the dashboard already knows, without SSH or touching the snapshots, so a tool may ask every minute.

## Not included

- Metrics for Prometheus; see the [ideas](../ideas.md).
- [Push notifications](push-notifications.md); a feature of their own.
- Restarting anything: what a tool does with *unhealthy* is up to the tool.

## Decisions

- **Two addresses**: Docker's `HEALTHCHECK` uses `/health`, which a late backup does not fail, as a tool that restarts unhealthy containers would not fix a late backup by restarting Mnemosynce. Monitoring tools use `/health/backups`.
- **Status and counts only** without a login: no task names.

## Done when

- [x] `/health` and `/health/backups` answer without a login, with `200` or `503` and the counts
- [x] `/health/backups` fails when a task is late, by the same rule as the dashboard
- [x] The image sets a `HEALTHCHECK` on `/health`
- [x] The monitoring and Docker guides describe both, with an example for a monitoring tool
