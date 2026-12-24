---
icon: lucide/mail-open
---

# Email through a server without a password

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.1.0](../changelog.md#v110) | Released in v1.1.0: [#201](https://github.com/mark-me/mnemosynce/pull/201) | [#198](https://github.com/mark-me/mnemosynce/issues/198) | [Email reports](email-reports.md), [The mail server](../../user/configuration.md#the-mail-server) |

## Why

Some home networks have a mail relay: a server that takes mail from the machines in the network without a login, and passes it on. Mnemosynce refuses such a server, as `SMTP_HOST` needs a password. Whoever has a relay has to give Mnemosynce the login of a mail account instead, or gets no email.

## What you see

- **A mail server without a login** can be set in the environment, next to the settings there are.
- **The Email card** on the Connections page names the server and says that it is used without a login, and the test email goes through it.

## Rules

- **Without a login is something you set**, not what happens when the password is missing. A forgotten password still gives the message it gives now.
- **A login and no login at the same time** is refused, with a message that says which settings clash.
- **A setup that works now** keeps working without a change, Gmail included.
- **Everything that sends email** uses it: the reports, the weekly summary, the warnings and the test.

## Not included

- A mail server in the image: Mnemosynce sends to one that is there.

## Decisions

- **`SMTP_LOGIN=none`, a setting of its own**: an empty `SMTP_USER` or password can also be a mistake, and would then go unnoticed.
- **Not encrypted only when it is set on purpose and there is no login**: `SMTP_SECURITY=none` is refused without `SMTP_LOGIN=none`, so a password never goes over the network in the clear. What the reports say can then be read on the network; the guide says so.

## Done when

- [x] A report, a warning and the test email go through a server without a login
- [x] A missing password is still reported as missing
- [x] The Connections page says that the server is used without a login
- [x] The configuration guide describes it
