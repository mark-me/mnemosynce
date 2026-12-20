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
| A scheduled run is skipped when the previous run of the same task is still going, or still waiting for another task's run to finish. Only the application log notes it. | Low | A task whose runs take longer than the time between them, such as an hourly schedule with a backup of two hours, makes fewer backups than its schedule says, and nothing on the dashboard or in a report says so. A daily schedule whose run takes less than a day is not affected. | [Triggering a manual run](../user/scheduling.md#triggering-a-manual-run), [#90](https://github.com/mark-me/mnemosynce/issues/90) |

## 🔌 Connections and setup {#connections}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Every SSH key is offered to every host, and an SSH server refuses a login after a number of keys it does not accept (`MaxAuthTries`, 6 by default). | Low | With six or more keys made in the web UI, a host whose key comes later in the list, such as a remote store reached with a mounted key, refuses with *Too many authentication failures*: its backups or the sync fail, and so does the connection test. | [SSH keys](../user/ssh-keys.md#remote-sync-key-manual-setup), [#112](https://github.com/mark-me/mnemosynce/issues/112) |

## 📧 Email reports {#email}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Reports can only be sent through Gmail: the SMTP server is fixed to `smtp.gmail.com`. | Low | Someone without a Gmail account, or who does not want to use one, gets no reports. | [Gmail settings](../user/gmail-app-password.md), [#67](https://github.com/mark-me/mnemosynce/issues/67) |

## 🌐 Web UI {#web-ui}

None at the moment.

## 🐳 Docker image {#docker}

None at the moment.
