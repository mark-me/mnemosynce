---
icon: lucide/accessibility
---

# A web UI everyone can use

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.2.0](../changelog.md#v120) | Released in v1.2.0: [#206](https://github.com/mark-me/mnemosynce/pull/206) | [#193](https://github.com/mark-me/mnemosynce/issues/193) | [The web UI in your language](translations.md) |

## Why

Some of the web UI is only there for who can see it and use a mouse: explanations that show on hover, and icons and colours that carry meaning. No test checks whether it works with a keyboard or a screen reader, or whether the colours have enough contrast in both themes.

## What you see

- **With a keyboard**: every action can be reached and used, in a sensible order, and it shows where you are.
- **With a screen reader**: every button, field, icon and badge says what it is, and the progress of a backup is told without reading out every line of the log.
- **In both themes**: text and badges with enough contrast.
- **On a phone or tablet**: what shows on hover can be reached by touch too.

## Rules

- **The measure is WCAG 2.2, level AA.**
- **Every page is checked**, the setup wizard and the login included.
- **A test guards it**: an automatic check of every page in both themes, so a new page cannot fall back. It runs on every pull request that changes more than documentation, in a job of its own beside the other tests.
- **Checked by hand as well**, with a keyboard and a screen reader: an automatic check finds only part of the problems.
- **It comes before the translations**, so the new labels are translated along with the rest.

## Not included

- A theme of its own with high contrast.
- The documentation site; its theme is Zensical's.
- The configuration editor's own code: what CodeMirror does not support is named, and the [task form](task-form.md) is the other way to edit a task.

## Done when

- [x] Every page passes the automatic check in the light and the dark theme
- [x] Setting up, starting a backup, finding a file and restoring it work with a keyboard alone
- [x] The same works with a screen reader
- [x] What shows on hover can be reached with a keyboard and by touch
