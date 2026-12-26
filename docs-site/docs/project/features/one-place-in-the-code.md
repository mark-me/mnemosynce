---
icon: lucide/blocks
---

# One place for each thing in the code

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.5.0](../changelog.md#v150) | Released in v1.5.0: [#295](https://github.com/mark-me/mnemosynce/pull/295), [#296](https://github.com/mark-me/mnemosynce/pull/296), [#297](https://github.com/mark-me/mnemosynce/pull/297), [#299](https://github.com/mark-me/mnemosynce/pull/299), [#300](https://github.com/mark-me/mnemosynce/pull/300), [#301](https://github.com/mark-me/mnemosynce/pull/301), [#302](https://github.com/mark-me/mnemosynce/pull/302), [#303](https://github.com/mark-me/mnemosynce/pull/303), [#305](https://github.com/mark-me/mnemosynce/pull/305), [#306](https://github.com/mark-me/mnemosynce/pull/306), [#308](https://github.com/mark-me/mnemosynce/pull/308) | [#276](https://github.com/mark-me/mnemosynce/issues/276) | [Architecture](../../developer/architecture.md), [Web application](../../developer/web-app.md) |

## Why

The code grew with every release, and some things are now done in more than one place. Seven patterns decide whether a path is on another machine, and they do not agree, so a local folder can be [taken for another machine](../known-issues.md#backups). More than twenty places in the web UI read the configuration by themselves, each with its own way to handle a mistake. Checking and saving the configuration is part of the editor's page, and other pages borrow it from there. A change then has to be made in several places, and one is easily forgotten.

## What you see

Nothing changes in how you use Mnemosynce, apart from the known issues that are fixed along the way. In the code:

- **Locations**: one module says whether a source or store is on this server or on another machine, and which user, host and path it has. The backup engine, the forms and the connection test all ask it.
- **Reading the configuration**: one function for the web UI, with one way to say what is wrong with the file.
- **Checking and saving the configuration**: a module of its own, used by the editor, the forms and the setup wizard. No page uses the inner functions of another page.
- **The setup wizard and the ordinary pages** share the HTML of what they both show, as they already do for the stores and the tasks.
- **Small things**: the two warning emails share their code, a step of a run is recorded in one place, and code that nothing uses is gone.

## Rules

- **Behaviour stays the same.** Where two places differ, a test first records what each does. Then one behaviour is chosen, and the pull request names the difference.
- **Tests come first.** What is about to change, and has no test yet, gets one on the code as it is. Those tests pass unchanged afterwards. A test may only change where it calls a function that moved, or records a fault that is fixed.
- **One thing per pull request**, so a fault can be traced to it and undone.
- **A valid configuration stays valid**, and a save leaves the same file as before. [What stays stable](../../user/updating.md#what-stays-stable) is not touched.
- **The backup engine uses nothing from the web UI**, as now.
- **All tests run on every step**, the functional ones too: they make real backups over SSH.

## Not included

- Splitting `scheduler.py`: it holds the locks and the stopping of a run, where a mistake costs most. It is [planned](planning-and-running.md) by itself for v1.7.0.
- Splitting `backup_task.py` and `database.py`: they are large, and their parts belong together.
- New settings or features.

## Done when

- [x] The actions on the Connections page have tests: testing, trusting a host key, installing a key and making a folder
- [x] One module decides what is on another machine, and the engine and the web UI both use it
- [x] The web UI reads the configuration through one function
- [x] No page uses the inner functions of another page
- [x] The setup wizard and the SSH keys, connections and configuration pages share the HTML they have in common
- [x] The tests written beforehand pass unchanged, and the functional tests pass
- [x] The developer guide describes the new modules
