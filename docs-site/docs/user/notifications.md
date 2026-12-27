---
icon: lucide/bell
---

# Emails and notifications

Mnemosynce tells you how your backups go by email, with a notification on your phone, or both. This page says what you hear and when, and how to set up the mail server and the notifications.

## :lucide-bell: How you hear that something is wrong

By email, with a [push notification](#push-notifications) through ntfy, Gotify or a webhook, or both:

| When | Email | Notification |
|------|-------|--------------|
| A run failed, or an earlier one was interrupted or missed | The [report](#email-reports), with the details and the logs | The task and the step that failed |
| [A backup stopped](monitoring.md#a-backup-that-stopped) | Yes | Yes |
| [A store fills up](space.md#the-local-store) | Yes | Yes |
| [A check of a snapshot](checking.md) found a fault, or the monthly check could not be done | Yes | Yes |
| [A trial of a restore](checking.md#trying-a-restore) failed, or the monthly trial could not be done | Yes | Yes |
| An email could not be sent | | Yes |
| A run went well, or the week is over | As [`email_when`](#email-reports) says | No |

- **A notification always means that something needs a look**, or that a warning is over. `email_when` does not change it.
- **They do not wait for each other.** When the email cannot be sent, the notification says so; when the notification cannot be sent, the application log says why. Neither changes the result of the backup.
- **A warning is repeated every three days**, both ways, and ended once. It counts as told when the email or the notification got through; when neither did, Mnemosynce tries again an hour later.

With neither set, the dashboard warns that you will not hear when a backup fails. It also warns when the settings of the notifications are not right.

## :lucide-languages: The language {#language}

Choose **Language of emails and notifications** on [the General page](configuration.md#the-general-page), or set `language` in the [configuration](configuration.md#top-level-fields): `en` for English, `nl` for Dutch.

- **It is one language for everyone** who gets them. The web UI still follows [each browser](index.md#language). The setup wizard starts with the language you use it in.
- **Without the setting it is English.** An update does not change the language of what you get.
- **Every email and every notification is in this language**, with its dates and sizes, from the web UI and from the command line.
- **A warning that the configuration is wrong** is in the language it still names, and in English when the file cannot be read.
- **The same in every language**: the log, also as an attachment, what rsync and SSH say, and what a [webhook](#push-notifications) gets besides the title and the message.
- **A language that does not exist** is refused when you save the configuration. When a backup finds one all the same, it runs as always, sends in English, and says so in the log.

An older version does not know the setting: it leaves it in the file and sends in English.

## :lucide-mail: Email reports

Mnemosynce emails its reports to `email_report`, through the [mail server](#the-mail-server) that is set. When, is a choice, under **Email reports** on [the General page](configuration.md#the-general-page), or as `email_when` in the [configuration](configuration.md#top-level-fields):

| Choice | `email_when` | What is emailed |
|--------|--------------|-----------------|
| After every run | `every_run` (the default) | A report after each run, also when all went well |
| Only when something failed | `failures` | A report after a run in which a task or a step failed, and after a run that follows a run that was interrupted or missed |
| A weekly summary | `weekly` | A summary once a week, plus a report right away when something failed, as with `failures` |

A report after a run summarises:

- Which tasks ran and whether they succeeded
- Elapsed time per task and per step
- Days since last successful run per task
- What went wrong, for each step that failed: the error as rsync or SSH gave it
- Attached log files for any failed steps
- Earlier runs that did not complete: runs that were [interrupted, and scheduled runs that were missed](monitoring.md#runs-that-did-not-happen) since the last report. The subject then says how many, such as *Back-up succeeded · 1 earlier run did not complete*
- The [checks of snapshots](checking.md) that ended since the last report or summary, each with what it found. A check that found a fault was emailed at once as well.

If `email_admin` is set to a different address from `email_report`, that address gets a copy (CC) of every report of a run in which something failed. The weekly summary goes to `email_report` only.

### The weekly summary

The summary goes out on `email_summary_day` at `email_summary_time` in the server's time zone, by default on Monday at 08:00, and covers the runs since the summary before:

- Every run that failed, was interrupted or was missed, first, each with its time and what went wrong. A run you stopped is not among them; the number of runs says how many were stopped.
- Per task: the number of runs, how many succeeded, and the last successful backup. A task that did not run that week is listed with 0 runs.
- Every [check of a snapshot](checking.md) of that week, with what it found, also those in a report after a run.

The subject says whether all went well, such as *Weekly back-up summary · all 14 runs succeeded* or *Weekly back-up summary · 2 problems*.

!!! note "The web app sends the summary"

    The summary needs Mnemosynce's web app to run, as it does in Docker. Without the web app, no summary goes out.

When the server is down at that moment, or the mail server does not answer, the summary goes out once it can; a summary that failed is tried again an hour later. With [notifications](#how-you-hear-that-something-is-wrong) set, one says that it could not be sent. The first summary after choosing `weekly` covers the time from that choice.

## :lucide-server: The mail server

The mail server that sends the reports is set where you start Mnemosynce, such as in `.env`, and never in `backup_config.yml`, so its password is not in the configuration. Your email provider says which values to use, often under *SMTP* or *outgoing mail*. Without `SMTP_HOST` the reports go through Gmail.

| Variable | Description |
|----------|-------------|
| `SMTP_HOST` | The mail server, such as `smtp.fastmail.com`. Without it, Gmail is used (see below) |
| `SMTP_SECURITY` | `starttls`: a connection that is encrypted after it opens, usually on port 587; `ssl`: encrypted from the start, usually on port 465; `none`: not encrypted, only [without a login](#a-mail-server-without-a-login). Without it, port 465 means `ssl` and any other port `starttls` |
| `SMTP_PORT` | The port. Default `587` with `starttls`, `465` with `ssl`, `25` with `none` |
| `SMTP_USER` | The login. Default: `email_sender` |
| `SMTP_PASSWORD` | The password, or `SMTP_PASSWORD_FILE` with the path of a file that holds it |
| `SMTP_LOGIN` | `none` for [a server without a login](#a-mail-server-without-a-login), instead of `SMTP_USER` and `SMTP_PASSWORD` |

Mnemosynce encrypts the connection, and checks the certificate of the server; a server that offers neither SSL nor STARTTLS is refused, unless `SMTP_SECURITY` is `none`.

=== "Docker"

    ```ini title=".env"
    SMTP_HOST=smtp.fastmail.com
    SMTP_SECURITY=ssl
    SMTP_USER=you@fastmail.com
    SMTP_PASSWORD=your-app-password
    ```

=== "Local / systemd"

    ```bash
    echo "your-app-password" > /etc/mnemosynce/smtp-password
    chmod 600 /etc/mnemosynce/smtp-password
    export SMTP_HOST=smtp.fastmail.com SMTP_SECURITY=ssl
    export SMTP_PASSWORD_FILE=/etc/mnemosynce/smtp-password
    ```

    [nix-sops](https://github.com/Mic92/sops-nix) users can point `SMTP_PASSWORD_FILE` at the decrypted secret file.

**Gmail** is used when `SMTP_HOST` is not set: `smtp.gmail.com` on port 465 with SSL, `email_sender` as the login, and `GMAIL_PASSWORD` (or `GMAIL_PASSWORD_FILE`) as its password. That password is an app password, not the password of the Google account; [Gmail app password](gmail-app-password.md) says how to make one.

Test the settings on **Settings → :lucide-sliders-horizontal: General**, below the form: the **Email** card names the server that is set, or says that its settings are not complete, and **Run test** sends a test email through it, saying which step failed if one does. When the mail server cannot be used, a backup still runs and is stored; the report is not sent, and the application log says why.

### A mail server without a login

A mail relay in your network takes mail from the machines around it without a login, and passes it on. Set `SMTP_LOGIN` to `none` to send through it:

```ini title=".env"
SMTP_HOST=relay.lan
SMTP_LOGIN=none
SMTP_SECURITY=none
```

- **`SMTP_LOGIN=none` is set on purpose**: without it, a password that is missing is reported as missing. Leave `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_PASSWORD_FILE` out; together with one of them it is refused.
- **`SMTP_SECURITY=none`** sends without encryption, on port 25 unless `SMTP_PORT` says otherwise. It works only with `SMTP_LOGIN=none`, so a password never goes over the network in the clear. Leave it out when the relay offers STARTTLS with a certificate that can be checked; one with a certificate of its own needs `none`.
- **The reports can then be read on the network** between Mnemosynce and the relay: they name your tasks, paths and errors. Use it only for a relay in a network you trust.

The **Email** card on the General page then shows *no login*, and *not encrypted* where that is set. When the test says that the server refused the message, the relay may need a login after all, or not take mail from this machine: allow its address in the settings of the relay.

### Without email

Leave `email_sender` and `email_report` both out of the configuration, and Mnemosynce sends no email: no reports, no weekly summary and no warnings. Set [push notifications](#push-notifications) instead, or the dashboard is the only place that shows a failure; it says so with a warning as long as neither is set.

## :lucide-smartphone: Push notifications

Mnemosynce can send a short message to your phone or another service when something needs a look, next to the emails or instead of them. [How you hear that something is wrong](#how-you-hear-that-something-is-wrong) says when. It is off until you set it, in the same place as the [mail server](#the-mail-server), and never in `backup_config.yml`: who knows the address may be able to send to it or read along.

| Variable | Description |
|----------|-------------|
| `NOTIFY_SERVICE` | `ntfy`, `gotify` or `webhook`. Without it there are no notifications |
| `NOTIFY_URL` | The address the message goes to, see below, or `NOTIFY_URL_FILE` with the path of a file that holds it |
| `NOTIFY_TOKEN` | The token the service asks for, or `NOTIFY_TOKEN_FILE` with the path of a file that holds it |
| `WEB_URL` | The address of this web UI, such as `http://homeserver:5003`, for a link in the message. Without it the message has no link |

=== "ntfy"

    `NOTIFY_URL` is the server followed by the topic. `NOTIFY_TOKEN` is an access token, for a topic that needs one.

    ```ini title=".env"
    NOTIFY_SERVICE=ntfy
    NOTIFY_URL=https://ntfy.example.org/backups
    NOTIFY_TOKEN=tk_your-access-token
    WEB_URL=http://homeserver:5003
    ```

=== "Gotify"

    `NOTIFY_URL` is the server, and `NOTIFY_TOKEN` the token of an application you make in Gotify under **Apps**.

    ```ini title=".env"
    NOTIFY_SERVICE=gotify
    NOTIFY_URL=https://gotify.example.org
    NOTIFY_TOKEN=your-application-token
    WEB_URL=http://homeserver:5003
    ```

=== "Webhook"

    For anything else that takes a message, such as Home Assistant. This one is for who sets up the receiving side: `NOTIFY_URL` gets a `POST` with JSON; a `NOTIFY_TOKEN` is sent as `Authorization: Bearer`.

    ```ini title=".env"
    NOTIFY_SERVICE=webhook
    NOTIFY_URL=http://homeassistant.lan:8123/api/webhook/your-webhook-id
    WEB_URL=http://homeserver:5003
    ```

    ```json title="What the address gets"
    {
      "app": "mnemosynce",
      "event": "run_failed",
      "problem": true,
      "title": "Backup failed: ServerData",
      "message": "ServerData: the sync step failed",
      "url": "http://homeserver:5003"
    }
    ```

    `event` is `run_failed`, `configuration`, `backups_stopped`, `store`, `check`, `trial`, `email_failed` or `test`. `problem` is `false` when a warning is over, and for a test.

!!! warning "A public server reads along"

    A notification names your tasks and what is wrong with them. With a server of someone else, such as `ntfy.sh`, that goes to them, and on `ntfy.sh` anyone who knows the topic can read it. Run [ntfy](https://docs.ntfy.sh/install/) or [Gotify](https://gotify.net/docs/install) yourself, for example in a container next to Mnemosynce, or at least choose a topic that nobody can guess. An address that starts with `http://` is not encrypted: use it only in a network you trust.

Test the settings on **Settings → :lucide-sliders-horizontal: General**, below the form: the **Notifications** card names the service and its server, or says what is wrong with the settings, and **Run test** sends a notification, saying why when it does not arrive at the service. When the address sends on to another one, set that other address.
