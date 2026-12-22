---
icon: lucide/life-buoy
---

# The help of the running version

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.8.0](../changelog.md#v080) | Released in v0.8.0: [#129](https://github.com/mark-me/mnemosynce/pull/129) | [#128](https://github.com/mark-me/mnemosynce/issues/128) | [D5](../decisions.md#d5) · [A web UI without internet](offline-web-ui.md) |

## Why

The web UI's help links went to the published documentation, which describes the latest code on `main`. Someone who runs an older version, or a newer one before its release, read about fields, pages and rules their version does not have, or missed what it does have. The help should describe the version that runs, and work without internet, as the rest of the web UI does.

## What you see

The **Help** item in the navbar and every question mark next to a page title, card or field open the user guide in a new tab, at `/help/` of Mnemosynce itself: the same guide as on the documentation site, as it was when this version was built. It has the user guide's pages only; the developer guide and the project pages stay on the [documentation site](https://mark-me.github.io/mnemosynce/).

## Rules

- **The image holds the user guide of its own version**, built from `docs-site/docs/user` when the image is built. Only the built pages go into the image, not the tools that build them.
- **The foot of each help page says its version**, after the copyright: "· version 1.0.0", so a page printed or kept open says which version it describes.
- **No login is needed for the help**: it is the same text as on the public documentation site, and a help link on the login page works too.
- **Nothing loads from outside**: no fonts from Google, and no diagrams, for which the theme would fetch its script from another site. The build fails when a page would load something from outside.
- **Without the built help**, as when running from the source before building it, the help links go to the published documentation, as before.
- **`DOCS_URL`** still sends the help links to another copy of the documentation.

## Not included

- The developer guide, the roadmap, the changelog and the other project pages: they are for working on Mnemosynce, not for using a running copy. The version in the footer links to its release notes on GitHub.

## Decisions

- **The help is part of the image** ([D5](../decisions.md#d5)): the user guide is built into it, and the web app serves it.
- **The four steps of the setup wizard are a line of text**, not a diagram: a diagram would make the help load its script from outside.
- **The README points to the issue forms** for a bug or a feature request, to the roadmap for what is planned, and to the security policy for a vulnerability; not to the project board, which is a working board.

## Done when

- [x] The image holds the user guide of its own version, and the web app serves it under `/help/` without a login
- [x] Every help link and the navbar's Help go there; without that build, as in development, they go to the published documentation, and `DOCS_URL` still sends them elsewhere
- [x] The help loads nothing from outside the web app, and its build fails when a page would
- [x] The developer and project pages stay on the documentation site only
- [x] The README says how to report a bug or ask for a feature
