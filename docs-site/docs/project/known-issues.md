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

None at the moment.

## ⏰ Scheduling {#scheduling}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The weekday in a cron expression is counted from Monday, not from Sunday as in cron: `0` is Monday and `6` is Sunday. | Medium | A schedule for Sunday, such as the preset *Weekly Sun 03:00* (`0 3 * * 0`), runs on Monday, and `1-5` runs from Tuesday to Saturday. Names such as `sun` or `mon-fri` work as expected. | [Cron reference](../user/scheduling.md#cron-expression-reference), [#87](https://github.com/mark-me/mnemosynce/issues/87) |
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
