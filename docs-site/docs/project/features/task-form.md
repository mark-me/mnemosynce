---
icon: lucide/list-checks
---

# A form to edit tasks

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.11.0](../changelog.md#v0110) | Released in v0.11.0: [#156](https://github.com/mark-me/mnemosynce/pull/156) | [#108](https://github.com/mark-me/mnemosynce/issues/108) | [Configuration](../../user/configuration.md), [Setup wizard](../../user/setup-wizard.md) |

## Why

Tasks are written in YAML, in the config editor. That asks the administrator to know the field names, the form of a remote source, the indentation, and the rules that only show when the editor refuses a save. Most changes are small, such as a task added or an exclude more, and a form with each field explained and checked makes them without a look at the guide.

## What you see

- **Tasks**, a page with the tasks as a list, each with *Edit*, and *Add a task*.
- **A form per task**, with every task field, each with a line on what it does and a link to the guide:
    - the name;
    - the source: a local folder, or a machine and a folder, with the hosts and keys Mnemosynce knows to pick from;
    - the excludes, one per line;
    - before the backup: none, a [ready-made dump](dump-settings.md), or a command, with its time limit;
    - the schedule: the global one, one of its own, or none, with the next runs shown, as on the Schedule page;
    - the [bandwidth limit](bandwidth-limit.md) of its sync.
- **Checked as you type**: a name in use, a local folder that does not exist, a host Mnemosynce has no trusted host key for, a cron expression that is not valid. Each message says what to do, and links to where it is done, such as *Trust host key*.
- **The YAML editor stays**, for everything else and for whoever prefers it.

## Rules

- **The form and the editor write the same file**, `backup_config.yml`: a task saved by the form is in the editor, and the other way round.
- **The rest of the file stays as it was**: its comments, the order of the tasks and fields, and the fields the form does not know, also within the task. The form changes only what it shows.
- **The checks are the editor's**: a save is refused for the same reasons, with the same messages, so the two never disagree on what is valid.
- **A changed source host** leads to the connection test, as a save in the editor does now.
- **A task deleted** keeps its snapshots: the form says where they are, and that they stay until removed by hand.
- **Renaming a task** says what it means: a new task folder, a new run history, and the old snapshots left where they are under the old name.

## Not included

- The settings at the top of the file, such as the stores and the email addresses: they are set once, in the setup wizard and the editor.
- Editing several tasks at once.

## Done when

- [x] A task can be added, edited and deleted with the form, with each field explained
- [x] The form checks as you type, with the same rules and messages as the editor
- [x] A save keeps the comments, order and unknown fields of the file
- [x] The configuration guide describes the form next to the YAML
