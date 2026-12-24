---
icon: lucide/bell
---

# Push notifications

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.1.0](../changelog.md#v110) | Released in v1.1.0: [#202](https://github.com/mark-me/mnemosynce/pull/202) | [#191](https://github.com/mark-me/mnemosynce/issues/191) | [Email reports](email-reports.md), [A warning when backups stopped](stale-backup-warning.md), [A health check](health-check.md) |

## Why

Email is the only way Mnemosynce tells you something by itself. When the mail server refuses the login or is down, the message that a backup failed does not arrive either, and nobody notices. Many people who run a home server have ntfy or Gotify already, and would rather have a failure on their phone than in a mailbox.

## What you see

- **A notification** when a run failed, when backups stopped, when a store is filling up and when a check of a snapshot found a fault; and when an email could not be sent.
- **Short text**: the task and what is wrong, with a link to the web UI when its address is set. The email keeps the details.
- **A test button** next to the one for email, which sends a notification and shows the error when it fails.

## Rules

- **Three kinds**: ntfy, Gotify, and a webhook that gets a JSON message, for anything else.
- **Next to email or instead of it.** Email stays as it is for who sets nothing.
- **Off by default**, and there is no server filled in. With a public server, such as ntfy.sh, the names of the tasks go to someone else; the guide says so, and how to use a server of your own.
- **The address and the token stay out of the configuration**, as the mail server's password does: in the environment, or in a file it points to.
- **The same moments as the emails**: a warning is repeated and ended as its email is, not every hour.
- **A notification that fails** is logged and does not change the result of the backup. Email and notifications do not wait for each other.

## Not included

- Buttons in a notification, such as starting a backup again.
- Other services, such as Telegram or Matrix: ntfy, Gotify or the webhook can pass a message on.
- A weekly summary as a notification.

## Decisions

- **Failures and warnings only**, not every run: a notification then always means that something needs a look.
- **The address is set in the environment**, as the token is: an ntfy topic on a public server is as good as a password.
- **`email_sender` and `email_report` are optional, but only together**: one without the other is a mistake. With neither email nor notifications the backups run, and the dashboard warns that you hear from nowhere.
- **A warning is told when either got through**: when the email cannot be sent the notification says so, and the next one is due after three days. Trying the email again every hour would bring the notification every hour too.
- **One service at a time**: ntfy and Gotify reach every device already, and a webhook can pass a message on.

## Done when

- [x] A failed run and each warning arrive through ntfy, Gotify and a webhook
- [x] An email that could not be sent gives a notification
- [x] The test button shows whether it works, and why not
- [x] A configuration without notifications behaves as before
- [x] The monitoring and configuration guides describe it
