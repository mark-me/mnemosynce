---
icon: lucide/palette
---

# Buttons and colours that mean something

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.5.0](../changelog.md#v150) | Released in v1.5.0: [#319](https://github.com/mark-me/mnemosynce/pull/319), [#320](https://github.com/mark-me/mnemosynce/pull/320) | [#280](https://github.com/mark-me/mnemosynce/issues/280) | [A web UI everyone can use](accessibility.md) |

## Why

Buttons are blue, green, yellow and light blue without a rule behind it. A green button can start a backup or go to the next step, and a yellow one can be a warning or an ordinary action. Pages also have several filled buttons that all ask for attention, so the one you most likely need does not stand out.

## What you see

- **One filled button per page**: what you most likely came to do, such as saving a form or going to the next step.
- **The other buttons are outlined in grey.**
- **Red is for what removes or replaces something**, such as deleting a task, or an import over the configuration there is, and for stopping a backup.
- **Yellow is for going on after a warning**, such as saving a changed store, or using a store as it is.
- **Green, yellow and red elsewhere say how something is**: succeeded, needs a look, failed.

## Rules

- **What a button does, its text and its place stay the same**, on the pages that do not get a design of their own in this release.
- **A page with several equal actions**, such as the tests on the Connections page, or an export and an import, has no filled button. Nor has a page that only shows something, such as the dashboard.
- **A window or a warning that asks for confirmation** has a main button of its own.
- **The setup wizard follows the same rule**: the filled button goes to the next step, once that is possible. In its configuration editor it saves first, while there is something to save.
- **Colour is never the only sign**, and the contrast stays at [WCAG 2.2, level AA](accessibility.md#rules).
- **The rule is in the developer guide**, for new pages.

## Not included

- Another theme or other brand colours.
- Moving things between pages: Schedule, Dashboard and Snapshots have designs of their own, and the other pages are [ideas](../ideas.md#web-ui-and-code) for later.

## Done when

- [x] Every page follows the rules, with a test that counts the filled buttons of each page
- [x] Every page passes the accessibility test in the light and the dark theme
- [x] The developer guide has the rule
- [x] The screenshots are made again
