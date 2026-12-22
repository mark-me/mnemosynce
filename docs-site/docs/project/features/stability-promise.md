---
icon: lucide/badge-check
---

# What stays stable

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.0.0](../changelog.md#v100) | Released in v1.0.0: [#161](https://github.com/mark-me/mnemosynce/pull/161), [#165](https://github.com/mark-me/mnemosynce/pull/165), [#166](https://github.com/mark-me/mnemosynce/pull/166) | [#59](https://github.com/mark-me/mnemosynce/issues/59) | [Updates and what stays stable](../../user/updating.md), [Changelog](../changelog.md) |

## Why

Before 1.0, anything could still change between versions. A backup tool is set up once and then left to run for years; an update must not break it, and its snapshots must stay readable without Mnemosynce.

## What you see

- **A page for self-hosters** that lists what stays stable, and what a major version may change.
- **Update notes** in the changelog for every release that change something on that list, with what to do.
- **Image tags to follow**: `1` follows every 1.x release, so an update can be left to a tool such as Watchtower without breaking anything; `1.0` follows the fixes of 1.0; `latest` is the newest release. There is no image of the main branch ([D6](../decisions.md#d6)).
- **Going back to an older version**: the page says that it is not promised, and how: by importing an export made with that older version.

## Rules

From 1.0 on, these change only in a new major version, and then with a way over:

- **The configuration file**: the fields, what they mean, and their defaults. New optional fields may come in any version.
- **The data folder**: where the configuration, the schedule, the setup state, the run history and the SSH keys are.
- **The snapshots**: dated folders of plain files per task, locally and on the remote store, to restore with `cp`.
- **The environment variables** and the Docker volume.
- **The addresses for other tools**: the login, and `/health` and `/health/backups` with their answers.
- **An export to move to another server** imports into every newer version of the same major version.
- **The run history** opens in the next version, with its runs, which a migration brings over.

Not on the list, free to change in any version: the look of the web UI, its URLs except those above, the JSON of the progress view (`/progress/state`), the log format, the report email's layout, and the files Mnemosynce keeps next to the snapshots for its own use.

## Not included

- A promise about the Python code as a library: Mnemosynce is an application.

## Decisions

- **`latest` is the newest release, not the main branch**: most compose files name `latest`, and with it a self-hoster gets what the promise covers. Before 1.0, `latest` followed the main branch; that build was called `main` for a while, until [D6](../decisions.md#d6) stopped it.
- **The weekly rebuild is of the newest release**: `latest` and the newest major version get Alpine's fixes between releases; a version tag stays the image it was released as, so it always names the same thing. Before 1.0.0 the weekly rebuild is of main, without `latest`, so no one on `latest` goes back to 0.11.0.
- **Going back is not promised**: an older version does not know the fields a newer one added, and may refuse the configuration. An export made with the older version imports into it.
- **`/health` and `/health/backups` are on the list, `/progress/state` is not**: the health addresses are made for monitoring tools, the progress JSON serves the web UI and may change with it.
- **The upgrade test runs the release's own code**: the data of each release is made by that release, in a git worktree of its tag, and kept in `tests/upgrade/<tag>/`, without the private keys.

## Done when

- [x] The page lists what stays stable and is linked from the user guide
- [x] A test upgrades the data of the previous release (configuration, schedule, setup state, run history) and checks that every task still runs and every run is still in the history
- [x] The guides are checked against the app: everything they describe works as described
- [x] The image has a tag per major version, `1`, and `latest` is the newest release; the code on the main branch is under `main`
- [x] The page says that going back to an older version is not promised, and how to do it with an export
