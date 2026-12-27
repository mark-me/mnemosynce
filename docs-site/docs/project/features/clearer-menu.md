---
icon: lucide/menu
---

# A menu that follows what you do

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.7.0](../changelog.md#v170) | Released in v1.7.0: [#376](https://github.com/mark-me/mnemosynce/pull/376) | [#372](https://github.com/mark-me/mnemosynce/issues/372) | [A calmer Schedule page](calmer-schedule.md), [One page for what runs and what ran](activity-page.md) |

## Why

Three of the five items of the menu are for looking at something, and *Settings* is for setting things up. *Schedule* is among the first, while you set it once and rarely come back. The history of the runs is not in the menu at all: you reach it from the dashboard or the Progress page, while "what happened last night?" is one of the questions you open the app with.

Under *Settings*, *Configuration* sounds like more settings, or like the place to start. It opens the file with all of them as YAML, which somebody who is new does not expect, and the page does not say that the other pages write that same file. The way back to an earlier version is behind a button there, where it is not found by who needs it most.

## What you see

- **What you look at is in the menu itself**: Dashboard, Progress, History and Snapshots.
- **What you set up is under Settings**, in three parts with a line between them:
    1. General, Tasks, Schedule and Machines: all that most people need.
    2. **Earlier settings**, to go back to a version from before a change, and Move to another server.
    3. *For advanced users*: **Configuration file (YAML)**.
- **The page of the file says what it is**: the file behind General, Tasks and Schedule, which write it for you.

## Rules

- **What the pages do does not change**, and neither do their addresses: only the way to them and what they are called.
- **The menu marks where you are**: *Settings* and *Schedule* on the Schedule page, *History* on the history, which marked the dashboard before.
- **General and Tasks have no button to the file any more.** When the file has a mistake they still lead to the editor, as that is where it is put right.
- **The links to the schedule and the history on other pages stay**, such as those on the dashboard.
- **The mark that a backup is running** stays with *Progress*.
- **The schedule has an icon of its own**, a calendar: it had the clock of the history.
- **The menu of the setup wizard** stays as it is, and so does its way to write the YAML yourself.

## Not included

- Another name for *Dashboard* or *Snapshots*.
- Hiding the file: it is the only place to put a mistake in it right.
- Progress and History on one page: that is [a feature of its own](activity-page.md), which came with v1.8.0.

## Done when

- [x] Schedule is in the Settings menu, and History has its own item in the menu
- [x] The configuration file is apart, for advanced users, and says that the other pages write it
- [x] Earlier settings are in the menu, and not only behind the file
- [x] The menu marks the page you are on
- [x] Every address stays as it was
- [x] It works with the keyboard, a screen reader and on a phone
- [x] The guide names the new places, with new screenshots, and the web UI has it in Dutch
