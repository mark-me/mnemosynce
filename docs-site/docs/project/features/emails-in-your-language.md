---
icon: lucide/mails
---

# Emails and notifications in your language

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.8.0](../changelog.md#v180) | Released in v1.8.0: [#390](https://github.com/mark-me/mnemosynce/pull/390), [#392](https://github.com/mark-me/mnemosynce/pull/392), [#393](https://github.com/mark-me/mnemosynce/pull/393) | [#350](https://github.com/mark-me/mnemosynce/issues/350) | [The web UI in your language](translations.md), [Push notifications](push-notifications.md), [Email reports](email-reports.md) |

## Why

The web UI is in Dutch or English, but what it sends is in English only. The email that says a backup failed is what you read when something is wrong, perhaps on a phone and in a hurry, and someone else in the house may read it too. The web UI follows the browser; an email is sent without one, so its language has to be set.

## What you see

- **Language of emails and notifications** on the *General* page: English or Nederlands.
- **Every email in that language**: the report after a run, the weekly summary, the warnings, the result of a check and the test email, with their subjects, dates and sizes.
- **Every notification in that language** too, with the same words as the email.
- **The setup wizard** starts with the language you use it in.

## Rules

- **One language for the installation**, in the configuration as `language`, such as `language: nl`. It is what is sent to everyone; the web UI still follows each browser.
- **Without the setting it stays English**, so an update changes nothing until you choose.
- **A backup never fails on the language.** One that does not exist is refused when the configuration is saved. When a run finds one all the same, it sends in English and the log says so.
- **A text without a translation shows in English**, never as a code or an empty place.
- **What programs read stays the same**: the `event` and the names of the fields that a webhook gets, and the names of the attached files.
- **The log stays English**, also as an attachment, and so do the output of rsync and SSH and what is stored in the database.
- **A warning that the configuration is wrong** is in the language it still names, and in English when that cannot be read.
- **The backup engine uses nothing from the web UI**, as now, and a run from the command line sends in the same language. The engine gets its own translations, and the web UI takes the engine's messages from there, so a text is translated once.
- **A test finds what is missing**: a text in an email or a notification that cannot be translated, or that has no Dutch translation.
- **It reads as the web UI does**, with the same words and with *je*. The owner reads the Dutch before it is released.

## Not included

- A language per receiver.
- The guide, the help and the log in Dutch.
- Languages other than Dutch and English; adding one stays a matter of adding its translations. [Help with that](help-with-translations.md) is planned for v1.9.0.
- Changing what the emails say, or how they look.

## In parts

1. The setting, the translations of the engine, and the notifications.
2. The warnings, the result of a check, the weekly summary and the test email.
3. The report after a run.

## Done when

- [x] The language is set on the *General* page and in the setup wizard, and a value that is not right is refused
- [x] Every email and every notification is in that language, from the web UI and from the command line
- [x] Without the setting, every email and notification is the same as before, with a test
- [x] What a webhook gets keeps its fields and its `event`, in every language
- [x] A test fails on a text without a Dutch translation, and a message of the engine is translated in one place
- [x] The owner has read the Dutch emails, one of each kind
- [x] The guide describes the setting, and what an older version does with it
