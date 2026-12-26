---
icon: lucide/languages
---

# The web UI in your language

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.2.0](../changelog.md#v120) | Released in v1.2.0: [#208](https://github.com/mark-me/mnemosynce/pull/208), [#210](https://github.com/mark-me/mnemosynce/pull/210), [#211](https://github.com/mark-me/mnemosynce/pull/211) | [#194](https://github.com/mark-me/mnemosynce/issues/194) | [A web UI everyone can use](accessibility.md), [The help of the running version](help-in-the-app.md) |

## Why

The web UI was in English only. Restoring a file is something others in the house may have to do as well, at a moment that is stressful enough, and not everyone reads English easily.

## What you see

- **The web UI in Dutch or English**, the first time in the language of the browser.
- **A choice of language** in the menu, on the login page too, which each browser keeps: someone else in the house can have another one.
- **Dates, times and sizes** as is usual in that language.

## Rules

- **Dutch first**, next to English. Another language can be added without changing the code.
- **A text without a translation shows in English**, never as a code or an empty place.
- **What is stored stays English**, in the database and the log, and is translated when it is shown. Earlier runs are in the language of the page too, and another language needs nothing from them.
- **What Mnemosynce does not write itself stays as it is**: names of tasks and files, and the output of rsync and SSH.
- **The configuration file stays the same in every language**: its fields, values and the names in the log do not change.
- **A test finds what is missing**: a text in the web UI that cannot be translated, or that has no Dutch translation.
- **It works without internet**: the translations are in the image.
- **Dutch says *je***, and keeps *backup* and *snapshot*. To restore is *terugzetten*, a schedule is a *schema* and a task a *taak*.
- **Someone who speaks a language well reads it before it is added.** The test tells whether a translation is missing, not whether it is right. The owner reads the Dutch.

## Not included

- The documentation and the help: they stay in English, and the web UI says so where it links to them.
- The log.
- The emails and [push notifications](push-notifications.md): they are sent without a browser, so they need a language in the configuration. That is [planned](emails-in-your-language.md) for v1.8.0.

## In parts

1. The language and its choice, dates and sizes, the test, the menu, the login, and finding, comparing and restoring from snapshots.
2. The dashboard, the progress, the history and the schedule, with the messages that are kept in the database in English, such as how a check ended.
3. The setup wizard, the configuration, the tasks, the connections, the SSH keys and moving to another server, with what is said when a setting of the mail server, the notifications or the configuration is wrong.

## Done when

- [x] Every page can be used in Dutch, the setup wizard and the messages included
- [x] The language follows the browser until one is chosen, and the choice is kept
- [x] A test fails on a text without a Dutch translation
- [x] The developer guide describes how to add a language
- [x] The user guide describes how to choose one
