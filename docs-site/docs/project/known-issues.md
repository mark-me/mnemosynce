---
icon: lucide/bug
---

# Known Issues

Problems found in Mnemosynce that are not fixed yet. Each one will be fixed or, where a choice is needed first, decided; the [roadmap](roadmap.md) says in which release, for those that are planned. A fixed issue leaves this page; the fix goes into the [changelog](changelog.md).

## 🧭 How to read this page {#how-to-read}

- **Risk** is how likely the problem is to bite, and how bad it is when it does: **High**, **Medium** or **Low**.
- **Impact** says who notices it, and what they see.
- **Decision** marks an issue where the fix depends on a choice the owner of the project makes first. Some of these may turn out to be meant as they are.
- **More** links to the page that explains the part of Mnemosynce involved, and to the issue on GitHub. The issues are in the [Mnemosynce project](https://github.com/users/mark-me/projects/2), each as a sub-issue of the feature that fixes it.

## 💾 Backups and snapshots {#backups}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| A backup that is stopped halfway, because the server or the container stopped, leaves today's snapshot half updated under its normal date. Today's snapshot starts as a hard-linked copy of the previous one, and rsync brings it up to date; when rsync itself fails the snapshot is removed (see below), but a stop gives it no chance to. A second run on the same day completes it; otherwise it stays. | Medium | The snapshot of that day holds a mix of the previous day's files and new ones, without any sign of it. Retention may keep it, and a restore from it may bring back older versions of some files. Mnemosynce syncs only after a backup that succeeded, which first completes the snapshot (on the same day) or makes a newer one. From then on the sync sends it to the remote store as it is, unless an earlier run that day had sent the complete snapshot already: then the remote store keeps that one. A sync started by hand before that, with `sync_backup_to_remote.sh`, sends the half-updated snapshot over the complete copy. | [Restoring](../user/restoring.md#understanding-the-snapshot-layout), [#60](https://github.com/mark-me/mnemosynce/issues/60) |
| When rsync fails on a second run on the same day, today's snapshot is removed, also when the first run had completed it. The removal is meant for the half-made snapshot of a failed backup, and does not tell the two apart. | Medium | That day's snapshot is gone, unless a later run that day succeeds. The next successful sync removes it from the remote store too, as it does with snapshots that retention removed. The snapshots of other days are not affected. | [Shell scripts](../developer/backup-engine.md#shell-scripts), [#61](https://github.com/mark-me/mnemosynce/issues/61) |
| A change to only the permissions or the owner of a file also changes that file in the earlier snapshots. Snapshots share unchanged files through hard links, and rsync applies such a change to the shared file instead of making a new one. The content of the earlier snapshots is not affected. | Low | A file restored from an older snapshot gets the permissions or owner it has now, not the ones it had then. | [Shell scripts](../developer/backup-engine.md#shell-scripts), [#62](https://github.com/mark-me/mnemosynce/issues/62) |
| A run that is interrupted by a restart of the server leaves no trace: a run is written to the history when it ends, and the report email is sent then too. | Medium | The dashboard and the history show the run before it as the last one, and no email says that a backup did not finish. | [Monitoring](../user/monitoring.md#full-history), [#63](https://github.com/mark-me/mnemosynce/issues/63) |

## ⏰ Scheduling {#scheduling}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| A scheduled run that falls in a time the server is down is skipped: it is not run when the server is back, and not reported. A run that starts more than five minutes late is skipped too. | Medium | After a power cut or an update at the wrong moment there is no backup that day, and nothing says so. The next scheduled run makes a backup as usual. | [Scheduling](../user/scheduling.md#schedule-persistence), [#64](https://github.com/mark-me/mnemosynce/issues/64) |
| Cron expressions are in UTC, not in the server's time zone. **Decision** | Low | A backup set for 02:00 runs at 03:00 or 04:00 in the Netherlands, and an hour earlier or later when summer time starts or ends. The schedule page says UTC with each time. | [Cron reference](../user/scheduling.md#cron-expression-reference), [#65](https://github.com/mark-me/mnemosynce/issues/65) |

## 🔌 Connections and setup {#connections}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| A remote host must answer a ping before SSH is tried, both in the connection test and before every backup and sync. Some machines do not answer ping while SSH works fine, such as Windows with its default firewall, or a network that drops ICMP. | High | Such a host cannot be backed up: a task with it as its source fails as *not reachable* without a backup, and the sync to a remote store on it is skipped, so the run fails. The connection test fails too, and the *Connection tested* check on the dashboard stays open. | [Step 3 — Connections](../user/setup-wizard.md#step-3-connections), [#66](https://github.com/mark-me/mnemosynce/issues/66) |

## 📧 Email reports {#email}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Reports can only be sent through Gmail: the SMTP server is fixed to `smtp.gmail.com`. | Low | Someone without a Gmail account, or who does not want to use one, gets no reports. | [Gmail settings](../user/gmail-app-password.md), [#67](https://github.com/mark-me/mnemosynce/issues/67) |

## 🌐 Web UI {#web-ui}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The web UI loads Bootstrap, its icons and the configuration editor (CodeMirror) from public CDNs. | Low | On a network without internet the UI loses its layout and icons, and the configuration shows as a plain text box, which can still be edited and saved. When only CodeMirror fails to load while Bootstrap's styles do, from the browser's cache for instance, the configuration cannot be edited, on the configuration page or in the setup wizard: the editor stays empty, and Bootstrap hides the text box behind it. Scheduled backups keep running. | [Web application](../developer/web-app.md), [#68](https://github.com/mark-me/mnemosynce/issues/68) |

## 🐳 Docker image {#docker}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The image is published for amd64 only. Alpine has published no updates for arm64 since 15 December 2026, so an arm64 image would keep `sqlite-libs` with four known HIGH vulnerabilities, which the image scan does not let through. | Medium | On an arm64 machine, such as a Raspberry Pi, pulling `latest` or `0.5.0` fails with *no matching manifest*; a container that is running keeps running. Stay on `ghcr.io/mark-me/mnemosynce:0.4.1` until this is fixed. | [Docker deployment](../user/docker.md#image), [#78](https://github.com/mark-me/mnemosynce/issues/78) |
