---
icon: lucide/image
---

# Screenshots of the web UI

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.0.0](../changelog.md#v100) | Released in v1.0.0: [#162](https://github.com/mark-me/mnemosynce/pull/162), [#163](https://github.com/mark-me/mnemosynce/pull/163) | [#147](https://github.com/mark-me/mnemosynce/issues/147) | [User guide](../../user/index.md), [What stays stable](stability-promise.md), [D5](../decisions.md#d5) |

## Why

The user guide describes the screens of the web UI in words: the dashboard, the progress view, the Snapshots pages, restoring and checking, the configuration editor, the schedule and the setup wizard. A reader has to picture each one, and finds the button the text names only by looking for it. A screenshot of the screen the text describes shows it at once.

## What you see

- **A screenshot per screen** in the user guide, next to the text that describes it, on the site and in the help of the web app.
- **In the reader's theme**: each screenshot in a light and a dark version, and the one that matches the guide's theme is shown, switching with it.
- **The same screens as the app of that version**: the screenshots are made from the app, so a screen that changed has a new screenshot in the same release.

## Rules

- **Made by a script, not by hand**: the script starts the web app with a demo configuration and a demo run history, opens each screen in a headless browser, in both themes, and saves the screenshots. Running it again gives the same screenshots for the same app.
- **Demo data only**: made-up tasks, hosts and paths, such as `photos` on `nas.example`. Nothing of a real server is in a screenshot.
- **Small enough for the image**: the help comes with the image ([D5](../decisions.md#d5)), so the screenshots do as well. They are compressed, and their total size stays within a limit the script checks.
- **Nothing from outside**: the screenshots are files in the guide, so the help still loads nothing from another site.
- **A screen the script cannot open fails it**, so a guide that names a screen that is gone is found when the screenshots are made.

## Not included

- Videos or animated images of a run.
- Screenshots of the emails.
- Screenshots in the developer guide.

## Decisions

- **Committed**: the script is run by hand when a screen changes, and before each release; the docs and image builds need no browser.
- **Playwright for Python**, with its Chromium, as a development dependency only, so every machine makes the same screenshots.
- **WebP**, at most **3 MB** for all of them together.

## Done when

- [x] Each screen the user guide describes has a screenshot next to its text, in a light and a dark version that follow the guide's theme
- [x] A script makes them from the web app with demo data, and fails on a screen it cannot open
- [x] The screenshots are in the help in the image, within the size limit
- [x] The developer guide says how to make them again
