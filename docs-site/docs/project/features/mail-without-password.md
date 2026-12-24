---
icon: lucide/mail-open
---

# Email through a server without a password

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.1.0](../roadmap.md#v110) | Planned | [#198](https://github.com/mark-me/mnemosynce/issues/198) | [Email reports](email-reports.md), [The mail server](../../user/configuration.md#the-mail-server) |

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

## Open questions

- How is it set: a setting of its own, or an empty `SMTP_USER`?
- The connection is always encrypted now, with a certificate that is checked. Many relays in a home network have no encryption, or a certificate of their own. Is an unencrypted connection allowed when it is set on purpose and there is no password to protect? The reports name tasks and paths, which are then readable on the network.

## Done when

- [ ] A report, a warning and the test email go through a server without a login
- [ ] A missing password is still reported as missing
- [ ] The Connections page says that the server is used without a login
- [ ] The configuration guide describes it
