---
icon: lucide/history
---

# The history of the configuration

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.11.0](../changelog.md#v0110) | Released in v0.11.0: [#155](https://github.com/mark-me/mnemosynce/pull/155) | [#109](https://github.com/mark-me/mnemosynce/issues/109) | [Configuration](../../user/configuration.md) |

## Why

A save in the config editor overwrites `backup_config.yml`. An exclude removed by mistake, a task deleted, a schedule changed: the version before is gone, and so is the answer to *what did this look like last month?*. The Docker guide advises keeping the file in version control, which most do not do.

## What you see

- **History**, on the config editor's page: every saved version, newest first, with its time and where the change came from: the editor, the [task form](task-form.md), the Schedule page, the setup wizard, an [import](move-server.md), or outside Mnemosynce.
- **The change** of each version against the one before, as lines removed and added.
- **Back to this version**: puts an old version back, after showing what will change.

## Rules

- **Every save is kept**, from wherever it comes in the web UI, with the file as it was written.
- **A change outside Mnemosynce**, such as an edit of the file on the server, is kept too: before the next save, a file that differs from the last version kept is kept first, marked *changed outside Mnemosynce*.
- **Going back is a save**: it passes the same checks, becomes the newest version, and can itself be undone. A version that no longer passes the checks, for example as it names a key that was deleted, is shown with the reason, and can be opened in the editor to fix.
- **All versions are kept**: a configuration is a few kilobytes, so years of changes take little space. They are in the data folder, so a backup of it keeps them, and an [export](move-server.md) takes them along.
- **Nothing in a version is secret** that the file does not already hold: passwords are not in `backup_config.yml`.

## Not included

- A history of the SSH keys or of the run history.
- Comparing two versions that are not next to each other; each version shows its own change.

## Done when

- [x] Every save from the web UI is kept, with its time and where it came from
- [x] A change made outside Mnemosynce is kept before the next save
- [x] Each version shows its change, and an old version can be put back, checked like any save
- [x] The configuration guide describes it
