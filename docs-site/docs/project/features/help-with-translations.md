---
icon: lucide/languages
---

# More languages, with the help of others

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.9.0](../roadmap.md#v190) | In progress | [#377](https://github.com/mark-me/mnemosynce/issues/377) | [The web UI in your language](translations.md), [Emails and notifications in your language](emails-in-your-language.md) |

## Why

Mnemosynce speaks English and Dutch. Another language needs no change in the code, only a file with its translations, and somebody who speaks it. But nothing tells that person that help is welcome or how to start. And once a language is there, every new text fails the tests until it is translated in that language too, so one volunteer without time holds up all other work.

## What you see

- **A guide for translators** in the docs: how to start, the tone, the words that are always the same, and what stays in English. It asks for no knowledge of Python.
- **`CONTRIBUTING.md`**, which GitHub shows to whoever opens an issue or a pull request, leads to that guide and to the developer guide.
- **A form to propose a language** among the issue forms, and an issue labelled `help wanted` for each language that is asked for.
- **Translating in the browser**, on [Weblate](https://weblate.org/), with the English text and its explanation next to the translation. What is translated there arrives as a pull request. Changing the file and opening a pull request yourself works too.
- **In Mnemosynce**, a new language in the menu once it is good enough to use.

## Rules

### A language that is not complete

- **English and Dutch are always complete**: the tests fail on a missing Dutch text, as now.
- **Another language may fall behind.** A missing text shows in English, fails no test, and holds up no pull request or release.
- **Every translation is checked for its values and markup**, in each language, as now: a mistake there can break a page.
- **A text whose English changed counts as missing**, so an old translation never says something that is no longer true.

### When a language is offered

- **A language is offered when nine tenths of its texts are translated and a second person who speaks it has read them.** Until then it is in the repository, and not in the menu. The owner decides, as the tests cannot tell whether a translation is right.
- **A language that was offered stays**, also when it falls behind. Somebody may have chosen it, and the language of the emails is a setting: a configuration that is valid [stays valid](../../user/updating.md#what-stays-stable).
- **One share for everything**: the web UI, the emails and the notifications count together, so a language is not offered for one and missing in the other.
- **Before a release**, the languages that fell behind are named in their issues, with how many texts are missing, in time for somebody to help.

### The translations

- **The list of words is per language**, and starts with what the word means here: task, snapshot, backup, local and remote store, sync, restore, host key. Each language chooses its word once, and how it addresses the reader.
- **A text that says too little by itself has an explanation**, such as a single word on a button. It is written in the code, next to the text.
- **A translation by a machine is a start, not a result.** It may go in when the pull request says so, and counts as translated once somebody who speaks the language has read each text.
- **Whoever translates is named** in the acknowledgements, when they want that.

### Weblate

- **It has the texts of the web UI, the emails and the notifications, and nothing else**: they are public already. It gets nothing from an installation, and Mnemosynce never connects to it, so there is still [no cloud service in between](../decisions.md#d4).
- **It changes only the files with translations, through a pull request** that runs the same checks as any other. It cannot write to `main`.
- **Without Weblate everything still works.** The files in the repository are what counts.

## Not included

- The documentation and the help in other languages: they are many times longer, and change with every release.
- The log, and what is stored in the database.
- Languages that are written from right to left: the pages were never tried that way, so it needs a design of its own.

## In parts

1. A language may fall behind: the tests, and which languages the menu and the setting offer.
2. The guide for translators, `CONTRIBUTING.md`, the form, and the explanations with the texts.
3. Weblate, and the call for the first language.

The first language itself has an issue of its own, which is done when a release has it, with the name of the translator in the acknowledgements. No release waits for it, as it depends on somebody else.

It comes after [v1.8.0](../changelog.md#v180), which added the texts of the emails and the notifications and moved some of the others, so nobody does part of the work twice.

## Open questions

- Which language is asked for first. One at a time gives each the attention it needs; German is the proposal.
- Whether Weblate hosts the project for free. It does so for public projects with a free licence, on request; when it says no, translating goes by pull request alone.

## Done when

- [x] A text that is missing in a language other than Dutch no longer fails the tests, and shows in English; a missing Dutch one still fails
- [x] A language is in the menu only once it is offered, and stays there after that; a test holds it to nine tenths when it is added
- [x] A translation that lost a value or markup still fails, in every language
- [x] The guide for translators is in the docs, and `CONTRIBUTING.md` and the README lead to it
- [x] The texts that say too little by themselves have an explanation
- [x] The form for a new language is there
- [ ] One language is asked for, in an issue of its own
- [ ] Translating in the browser works from a changed text to a merged pull request, or the guide says how to do it without
