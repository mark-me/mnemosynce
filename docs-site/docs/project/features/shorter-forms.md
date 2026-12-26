---
icon: lucide/list-collapse
---

# Shorter forms

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.7.0](../changelog.md#v170) | Released in v1.7.0: [#375](https://github.com/mark-me/mnemosynce/pull/375) | [#349](https://github.com/mark-me/mnemosynce/issues/349) | [A form to edit tasks](task-form.md), [A form for the general settings](settings-form.md), [A retention policy you can set](set-the-retention.md) |

## Why

The form of a task and the *General* page grew with every setting. Most tasks need a name, a source and perhaps what to leave out, but the form also shows a speed limit and when the task counts as late, each with a few lines of explanation. What matters is hard to find between what you rarely set.

## What you see

- **A task** starts with its name, its source, what to leave out, the database or app to dump, and its schedule. **More settings** opens the rest: the speed limit and when the task is late.
- **The *General* page** starts with the stores and the email. *More settings* opens the rest: the warning before the store is full, the speed limit and the monthly check.
- **The closed part says what is set in it**, such as *Speed limit 5M*, or that everything is as standard.
- **A hint is one short line.** The rest is in the guide, behind the link that is there now.

## Rules

- **Nothing that is set is hidden**: a value other than the standard one is named on the closed part.
- **It opens by itself** when something in it is wrong, or when a link leads to a field in it.
- **Saving does not depend on it**: the fields are saved the same, open or closed.
- **The fields, their names and what they do stay the same**, and a save leaves the same configuration as before.
- **A hint keeps what prevents a mistake**, such as what an empty field means and how a value is written.
- **Both forms do it in the same way**, and so does the setup wizard where it shows these fields. It works without JavaScript.
- **A setting that is added later** goes under *More settings* when it is rarely set, such as the [retention policy](set-the-retention.md) of v1.9.0.

## Not included

- An *expert mode*, or a choice of which fields are shown.
- Other pages, or new settings.

## Done when

- [x] A new task can be made without opening *More settings*, and the form fits on one screen of a laptop
- [x] The closed part names each value that is not the standard one, with a test for every field in it
- [x] An error in the closed part opens it and is announced
- [x] A save leaves the same configuration as before, open or closed
- [x] No hint is longer than one short line, and what was taken out is in the guide
- [x] It works with the keyboard, a screen reader and on a phone
- [x] The guide has new screenshots, and the web UI has it in Dutch
