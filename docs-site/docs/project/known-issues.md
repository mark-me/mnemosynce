---
icon: lucide/bug
---

# Known Issues

Problems found in Mnemosynce that are not fixed yet. Each one will be fixed or, where a choice is needed first, decided; the [roadmap](roadmap.md) says when. A fixed issue leaves this page; the fix goes into the [changelog](changelog.md).

## 🧭 How to read this page {#how-to-read}

- **Risk** is how likely the problem is to bite, and how bad it is when it does: **High**, **Medium** or **Low**.
- **Impact** says who notices it, and what they see.
- **Decision** marks an issue where the fix depends on a choice the owner of the project makes first. Some of these may turn out to be meant as they are.
- **More** links to the page that explains the part of Mnemosynce involved.

## 💾 Backups and snapshots {#backups}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| A backup that is stopped halfway, because the server or the container stopped, leaves today's snapshot half updated under its normal date. Today's snapshot starts as a hard-linked copy of the previous one, and rsync brings it up to date; when rsync itself fails the snapshot is removed, but a stop gives it no chance to. A second run on the same day completes it; otherwise it stays. | Medium | The snapshot of that day holds a mix of the previous day's files and new ones, without any sign of it. Retention may keep it, the sync sends it to the remote store, and a restore from it may bring back older versions of some files. | [Restoring](../user/restoring.md#understanding-the-snapshot-layout) |
| A change to only the permissions or the owner of a file also changes that file in the earlier snapshots. Snapshots share unchanged files through hard links, and rsync applies such a change to the shared file instead of making a new one. The content of the earlier snapshots is not affected. | Low | A file restored from an older snapshot gets the permissions or owner it has now, not the ones it had then. | [Shell scripts](../developer/backup-engine.md#shell-scripts) |
| A run that is interrupted by a restart of the server leaves no trace: a run is written to the history when it ends, and the report email is sent then too. | Medium | The dashboard and the history show the run before it as the last one, and no email says that a backup did not finish. | [Monitoring](../user/monitoring.md#full-history) |

## ⏰ Scheduling {#scheduling}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| A scheduled run that falls in a time the server is down is skipped: it is not run when the server is back, and not reported. A run that starts more than five minutes late is skipped too. | Medium | After a power cut or an update at the wrong moment there is no backup that day, and nothing says so. The next scheduled run makes a backup as usual. | [Scheduling](../user/scheduling.md#schedule-persistence) |
| Cron expressions are in UTC, not in the server's time zone. **Decision** | Low | A backup set for 02:00 runs at 03:00 or 04:00 in the Netherlands, and an hour earlier or later when summer time starts or ends. The schedule page says UTC with each time. | [Cron reference](../user/scheduling.md#cron-expression-reference) |

## 🔌 Connections and setup {#connections}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The connection test starts with a ping and stops when the host does not answer it, without trying SSH. Some machines do not answer ping, such as Windows with its default firewall, while SSH works fine. | Medium | Such a host can never pass the test, so the *Connection tested* check on the dashboard stays open. Backups to and from it work. | [Step 3 — Connections](../user/setup-wizard.md#step-3-connections) |

## 📧 Email reports {#email}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Reports can only be sent through Gmail: the SMTP server is fixed to `smtp.gmail.com`. | Low | Someone without a Gmail account, or who does not want to use one, gets no reports. | [Gmail settings](../user/gmail-app-password.md) |

## 🌐 Web UI {#web-ui}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The web UI loads Bootstrap, its icons and the configuration editor (CodeMirror) from public CDNs. | Low | On a network without internet the UI loses its layout and icons, and the configuration editor its highlighting. Backups are not affected. | [Web application](../developer/web-app.md) |
