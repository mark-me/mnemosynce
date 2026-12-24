---
icon: lucide/languages
---

# The web UI in your language

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.2.0](../roadmap.md#v120) | Planned | [#194](https://github.com/mark-me/mnemosynce/issues/194) | [A web UI everyone can use](accessibility.md), [The help of the running version](help-in-the-app.md) |

## Why

The web UI is in English only. Restoring a file is something others in the house may have to do as well, at a moment that is stressful enough, and not everyone reads English easily.

## What you see

- **The web UI in Dutch or English**, the first time in the language of the browser.
- **A choice of language** in the web UI, which is kept.
- **Dates, times and sizes** as is usual in that language.

## Rules

- **Dutch first**, next to English. Another language can be added without changing the code.
- **A text without a translation shows in English**, never as a code or an empty place.
- **What Mnemosynce does not write itself stays as it is**: names of tasks and files, and the output of rsync and SSH.
- **The configuration file stays the same in every language**: its fields, values and the names in the log do not change.
- **A test finds what is missing**: a text in the web UI that cannot be translated, or that has no Dutch translation.
- **It works without internet**: the translations are in the image.

## Not included

- The documentation and the help: they stay in English, and the web UI says so where it links to them.
- The log.

## Open questions

- Are the emails and [push notifications](push-notifications.md) translated too? They are sent without a browser, so they would need a language in the configuration.
- Is the choice kept in the browser or on the server? There is one administrator ([D3](../decisions.md#d3)), who may use more than one browser.
- Who checks a language the owner does not speak?

## Done when

- [ ] Every page can be used in Dutch, the setup wizard and the messages included
- [ ] The language follows the browser until one is chosen, and the choice is kept
- [ ] A test fails on a text without a Dutch translation
- [ ] The developer guide describes how to add a language
- [ ] The user guide describes how to choose one
