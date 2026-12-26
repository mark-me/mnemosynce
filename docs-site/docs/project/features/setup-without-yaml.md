---
icon: lucide/wand-sparkles
---

# Setup without YAML

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.4.0](../changelog.md#v140) | Released in v1.4.0: [#271](https://github.com/mark-me/mnemosynce/pull/271), [#272](https://github.com/mark-me/mnemosynce/pull/272), [#274](https://github.com/mark-me/mnemosynce/pull/274) | [#251](https://github.com/mark-me/mnemosynce/issues/251) | [A form for the general settings](settings-form.md), [Setup wizard](../../user/setup-wizard.md) |

## Why

The first step of the [setup wizard](../../user/setup-wizard.md) is an editor with an example configuration in YAML. So the first thing someone new to Mnemosynce does is change a file whose fields they do not know yet. The forms are there for later changes, while they help most at the start.

## What you see

The first step of the wizard becomes two, each a form:

1. **The stores and email**: where the snapshots go on this server, where their second copy goes, and whether reports are emailed, with the form of [the general settings](settings-form.md). The other settings have a default, and wait on the General page.
2. **The first task**: its name, its source and what to leave out, with [the task form](task-form.md). After a save: add another task, or go on.

The steps for the SSH keys, the connections and the schedule follow as they do now.

- **Import from another server** stays the other way to start.
- **Write the YAML yourself** is a link on the first step, to the editor as it is now, for whoever has a configuration already.

## Rules

- **What is filled in is kept** when you leave the wizard and come back: at the first step that is not complete.
- **A configuration without a task yet is not finished**: no backup runs, and nobody is warned about it, until the setup is done.
- **An existing configuration** that the wizard comes back for is shown in the forms, with what is missing. When it cannot be read, the wizard shows the editor with what is wrong, as now.
- **The editor starts with the example configuration**, for whoever writes the YAML themselves.
- **When backups run is asked once**, in the schedule step, not with the first task.
- **The result is the same file**: `backup_config.yml`, with a comment per part that says what it is for, so it reads well in the editor too.

## Not included

- [Recognising a database or an app](recognise-databases.md) in the source; that is planned for v1.6.0.
- Settings of the environment, such as the password of the web UI.

## Done when

- [x] A new installation can be set up from the first page to the first backup without seeing YAML
- [x] A configuration written by hand can still be used from the first step
- [x] Leaving and coming back loses nothing that was saved
- [x] The setup guide and its screenshots show the forms
