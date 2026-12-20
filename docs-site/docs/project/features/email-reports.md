---
icon: lucide/mail
---

# Email through any server, when you want it

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.7.0](../roadmap.md#v070) | Planned | [#55](https://github.com/mark-me/mnemosynce/issues/55) | [Known issues: email](../known-issues.md#email), [Gmail settings](../../user/gmail-app-password.md) |

## Why

- Reports can only go through Gmail: the server is fixed to `smtp.gmail.com`. Someone without a Gmail account, or with their own mail server, gets no reports.
- A report goes out after every run. With a daily backup that is an email a day that says all is well, and the one that says something failed drowns between them.

## What you see

- **Any mail server**: the server, port, user and password are settings, as the Gmail address and app password are now. Gmail stays the default, so an install that works now keeps working without a change.
- **A choice of when to be emailed**, on the schedule page and in the configuration (`email_when` in `backup_config.yml`):
    - **after every run**, as now;
    - **only when something failed**;
    - **a weekly summary**, with the runs of the week and any failure, plus an email right away when something fails.
- **A test email** on the connections page goes through the server that is set, and says which one.

## Rules

- **The settings** are environment variables, like the Gmail ones now: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` (or `SMTP_PASSWORD_FILE`), and `SMTP_SECURITY`: `ssl` (port 465) or `starttls` (port 587). Without `SMTP_HOST` it is Gmail with `GMAIL_ADDRESS` and `GMAIL_PASSWORD`, as now.
- **The From address** stays `email_sender` in the configuration; the recipients `email_report` and `email_admin` stay as they are.
- **Only when something failed** means: a task failed, a step failed, or a run was interrupted or missed (see [interrupted and missed runs](interrupted-and-missed-runs.md)). `email_admin` gets the same as now: a copy when something failed.
- **The weekly summary** goes out on a day and time that can be set, by default Monday morning. Per task it gives the number of runs, how many succeeded and the last successful backup; every run that failed, was interrupted or was missed is listed in full, first. An hourly task stays one line.
- **No password in the configuration file**: it stays in the environment or a file, as now.

## Not included

- Other ways to be told, such as ntfy or a webhook; see the [ideas](../ideas.md).
- Mail without a password (a relay on the local network); possible later with an empty password.

## Decisions

- **The choice of when to be emailed is in `backup_config.yml`**, next to the recipients, so it can be set on the Schedule page. The environment keeps only the mail server and its password.
- **The weekly summary counts the runs per task**, and lists only the runs that went wrong one by one.

## Done when

- [ ] Reports and the test email go through any SMTP server with SSL or STARTTLS
- [ ] An install that only has the Gmail settings works as before
- [ ] Each of the three choices sends what it says, and `email_admin` still gets the failures
- [ ] The guides describe the settings, with Gmail as one example
- [ ] The Gmail known issue is gone from the [known issues](../known-issues.md) page
