---
icon: lucide/sliders-horizontal
---

# A form for the general settings

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.4.0](../changelog.md#v140) | Released in v1.4.0: [#264](https://github.com/mark-me/mnemosynce/pull/264), [#267](https://github.com/mark-me/mnemosynce/pull/267), [#268](https://github.com/mark-me/mnemosynce/pull/268) | [#250](https://github.com/mark-me/mnemosynce/issues/250) | [A form to edit tasks](task-form.md), [Configuration](../../user/configuration.md#top-level-fields) |

## Why

The tasks have [a form](task-form.md), and the schedule and the emails have the Schedule page. The other settings can only be changed in YAML: the two stores, the email addresses, the warning for a store that fills up, the bandwidth limit for every task and the monthly check. Who wants to change an email address has to know the name of the field, and gets the editor with the whole file, where a slip can break something else.

## What you see

- **General**, a page under Settings, with a form for the settings that concern every task, each with a line on what it does and a link to the guide:
    - the local store: a folder on this server;
    - the remote store: a folder on this server, or a machine and a folder, with the machines Mnemosynce knows to pick from, as the source has in the task form;
    - email: on or off, and when it is on the sender, who gets the reports, and who gets a copy when something failed;
    - the number of days before the local store is full at which the warning comes;
    - the bandwidth limit of the sync, for every task without one of its own;
    - the monthly check, on or off.
- **Checked as you type**, with a message that says what to do.
- **A link to the Schedule page** for when the tasks run and when emails are sent. These settings stay there, in one place.
- **Which mail server and notification service are set**, with a link to their test on the Connections page. They cannot be changed here: they are set in the environment.
- **The YAML editor stays**, for whoever prefers it.

## Rules

- **The form and the editor write the same file**, `backup_config.yml`, and every save is a version in [the history of the configuration](config-history.md).
- **The rest of the file stays as it was**: its comments, its order, and the fields the form does not know. The form changes only what it shows.
- **A field left empty** is taken out of the file, so its default counts. The form shows that default.
- **The checks are the editor's**: a save is refused for the same reasons, with the same messages.
- **A changed store** says what it means before it is saved: the snapshots stay in the old place and are not moved, and the next backup starts from nothing in a new local store.
- **A changed machine** of the remote store leads to the connection test, as a save in the editor does.
- **A file that is not valid YAML** cannot be changed by the form: it says so, and links to the editor at the line.

## Not included

- Moving the snapshots to another store.
- What is set in the environment, such as the mail server and the notifications: it holds passwords, and stays outside the configuration.
- Another place for the schedule.

## Done when

- [x] Every field for all tasks in the configuration guide can be set without YAML, on this page or the Schedule page
- [x] The form checks as you type, with the same rules and messages as the editor
- [x] A save keeps the comments, order and unknown fields of the file
- [x] The page shows which mail server and notification service are set, with a link to their test
- [x] A changed store says what happens to the snapshots before it is saved
- [x] The configuration guide describes the form next to the YAML
