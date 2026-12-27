---
icon: lucide/component
---

# The parts of the code kept apart

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.12.0](../roadmap.md#v1120) | In progress | [#459](https://github.com/mark-me/mnemosynce/issues/459) | [One place for each thing in the code](one-place-in-the-code.md), [Architecture](../../developer/architecture.md) |

## Why

A module that does too much, or that knows too much of another one, often shows only after some time. Each pull request is a small step, and the review before a release looks at what changed since the last one. Nothing looks at how the parts depend on each other as a whole. The diagram on the architecture page is made by hand, and names a small part of the modules.

It comes before the features of [v1.13.0](../roadmap.md#v1130), so their code is held to it from the start.

## What you see

Nothing changes in how you use Mnemosynce. In the code and the developer docs:

- **Groups of modules**, such as backup, restore, check, messages, schedule and routes, with which group may use which. They are written down in one place.
- **A test that keeps to it**, with the other tests, so on every pull request. It names the module, what it uses, and why that is not allowed.
- **A diagram of the groups** on the architecture page, made from the code.
- **A look at the whole architecture**, now and then, that gives issues.

## Rules

### The groups and the test

- **Every module is in one group.** A new module that is in none makes the test fail, so somebody chooses.
- **The engine uses nothing from the web app**, as now, and a route uses no other route.
- **An import inside a function counts too.** It is often there to get around a circle, and hides it.
- **What does not fit today is on a list of exceptions**, each with its reason. The list only gets shorter: the test also fails when an exception is no longer needed.
- **Modules do not import each other in a circle.** A second check looks for that, as a circle inside one group does not show between the groups.
- **No new package for it** when Python's own `ast` can read the imports.

### The first exceptions to go {#first-exceptions}

Nine modules of the engine import `backup_task.py` only for something general that happens to be in it: the options of SSH, the reason why a command failed, what a task leaves out, and the lock of a task. That is half of the exceptions of today. They move to where they belong, in a pull request of its own after the test, so the test shows that they are gone ([#463](https://github.com/mark-me/mnemosynce/issues/463)). The code is moved and not changed, and the steps of a backup stay together.

### The diagram

- **It shows the groups, not the modules**: about 120 modules in one picture are unreadable. Below it is a table with the modules of each group.
- **It is made from the code** by a script, and a test fails when the page is out of date.
- **It takes the place of the part of the present diagram** that shows the modules. What that one says about the storage and the browser stays.

### The look at the whole architecture

- **Every three or four releases, and before v2.0.0.** `CLAUDE.md` says so.
- **It looks at** the groups and their exceptions, circles, and modules that grew or that many others use.
- **It gives issues**, and changes no code itself. Mark chooses what is done, and when.

### When a module is split {#when-a-module-is-split}

By the reasons it changes for, not by its length:

- **Split it** when its parts change for different reasons, when a part can be named and tested without the rest, and when the others then need to know less of it.
- **Leave it whole** when its parts change together, share the same data, or would have to call each other back and forth. A large module with a small, clear outside is better than five that know everything of each other.
- **Length is a reason to look**, and never a reason to split.
- **First move, then change**: a split changes no behaviour, has tests beforehand, and is a pull request of its own.

## Not included

- Splitting `backup_task.py` and `database.py`. They are large, and in v1.5.0 their parts were found to [belong together](one-place-in-the-code.md#not-included). The first look at the architecture asks it again, by the rules above.
- Solving the other exceptions. What is worth it gets an issue of its own.
- A rule about the number of lines.

## What there is today

Measured on 2026-12-27, with the imports inside functions: 120 modules with 596 imports between them.

- The engine imports nothing from the web app.
- `scheduler`, `runs`, `monthly_check`, `missed_runs` and `stale` form a circle. Three of them use `cron_trigger` of `scheduler`, which starts all three. A module of its own for reading schedules may take away a part of it.
- `general` and `setup_wizard` use `connections`, and `config_editor` uses `setup_wizard`: routes that use another route.

## Done when

- [ ] The groups and what each may use are in one place, and every module is in a group
- [ ] A test fails when a module uses what it may not, and when a new module is in no group
- [ ] The exceptions of today are on a list with a reason, and the test fails when one is on it that is no longer needed
- [ ] A check finds circles between modules, also inside one group
- [ ] The architecture page has a diagram of the groups made from the code, and a test fails when it is out of date
- [ ] `CLAUDE.md` says when to look at the whole architecture, that it gives issues, and when a module is split
- [ ] The behaviour of the app is the same
