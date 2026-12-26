---
icon: lucide/split
---

# Planning and running apart

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.7.0](../changelog.md#v170) | Released in v1.7.0: [#362](https://github.com/mark-me/mnemosynce/pull/362), [#363](https://github.com/mark-me/mnemosynce/pull/363) | [#346](https://github.com/mark-me/mnemosynce/issues/346) | [One place for each thing in the code](one-place-in-the-code.md), [Stop a running backup](stop-backup.md) |

## Why

`scheduler.py` does two things: it plans when each task runs, and it runs backups, checks and restores, one at a time. It holds the lock that keeps two runs apart, and the stopping of a run. Almost every part of the web UI uses it for one of the two, and each release adds something to it. A change to a schedule then touches the file in which a mistake can let two runs go at once. It was left out of [v1.5.0](../changelog.md#v150) for that reason, to be done by itself.

## What you see

Nothing changes in how you use Mnemosynce. In the code:

- **Planning** stays in `web/scheduler.py`: the schedules in the configuration, the jobs, and when each task runs next.
- **Running** gets a module of its own, `web/runs.py`: the one place for a run, the backup, the checks and the restores, stopping them, their progress, and closing what a restart interrupted.

## Rules

- **Behaviour stays the same.** This moves code; it does not improve it on the way. A fault that is found gets its own issue.
- **Tests come first.** What has no test yet about the locks and the stopping gets one on the code as it is. Those tests pass afterwards, and change only in where they find a function.
- **Planning uses running, and never the other way round.**
- **Each lock is in one module, with what it guards**, and is not used from outside it. Other modules ask for it by a function, as `try_reserve_run` does now.
- **Nothing keeps two names**: what uses a function that moved gets it from its new place.
- **It is the first of this release to be built**, so what comes after it is built on the new modules, and it is in use longest before the release.
- **All tests run on every step**, the functional ones too: they make real backups over SSH.

## Not included

- More than one run at a time.
- Another scheduler than APScheduler.
- Splitting `backup_task.py` and `database.py`: they are large, and their parts belong together.

## In parts

1. Tests for the locks and the stopping, on the code as it is.
2. The move of running to a module of its own.

## Done when

- [x] Tests record that two runs never go at once, that a run gives back its place however it ends, and that stopping reaches the right run
- [x] `web/scheduler.py` plans and `web/runs.py` runs, and a test keeps the second from using the first
- [x] The tests written beforehand pass, changed only in where they find a function
- [x] A backup, a check and a restore were each run, stopped and interrupted by a restart, with the image
- [x] The developer guide describes the two modules
