---
icon: lucide/activity
---

# One page for what runs and what ran

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.8.0](../roadmap.md#v180) | Planned | [#373](https://github.com/mark-me/mnemosynce/issues/373) | [A menu that follows what you do](clearer-menu.md), [A running backup on the dashboard](running-backup.md), [Stop a backup](stop-backup.md) |

## Why

The Progress page is about the run that is going, and has little to say when there is none, which is nearly always. What happened before is on another page, the history. Together they answer one question: what is Mnemosynce doing, and what has it done?

## What you see

- **Activity**, in the menu in the place of *Progress* and *History*.
- **At the top, what runs now**: the task, the steps, how far it is, **Stop**, and the log. When nothing runs, it is one line, with **Run now**.
- **Below it, what ran**: the history as it is, with the backups, the restores and the checks, and the choice of a task.
- **The log of the last run** can be unfolded while nothing runs, until Mnemosynce starts again, as now.

## Rules

- **A run that ends** shows how it went at the top, and goes into the history below without a reload.
- **The choice of a task and the page of the history are in the address**, as now. They are about the history alone: what runs now always shows.
- **The mark that a backup is running** is with *Activity* in the menu.
- **The old addresses** of Progress and History lead to the new page, with the task that was chosen.
- **A long log does not push the history out of sight**: it has a height of its own, as now.

## Not included

- Keeping the log of each run: the log is that of the last run, as now.

## Open questions

- Whether the log is open or folded while a backup runs.

## Done when

- [ ] One page shows the run that is going, with its log, and the history below it
- [ ] A run that ends moves into the history without a reload
- [ ] Everything the Progress and History pages could do has a place, with the tests they had
- [ ] The old addresses lead to the new page
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with new screenshots, and the web UI has it in Dutch
