---
icon: lucide/life-buoy
---

# Try a restore

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.11.0](../roadmap.md#v1110) | Planned | [#345](https://github.com/mark-me/mnemosynce/issues/345) | [Check a snapshot](snapshot-check.md), [Restore from the remote store](restore-from-the-remote-store.md), [The settings on the remote store](settings-on-the-remote-store.md) |

## Why

A backup is only as good as the restore. The [monthly check](../../user/checking.md) compares the files on both sides, and that says the copies are the same. It does not say that you get them back: that they can be fetched, that they open here with the right content, and that the recovery password still fits. You find that out on the day you need it.

## What you see

- **On the first night of the month**, after the monthly check, Mnemosynce fetches a few files of each task from the remote store and compares them with the snapshot here.
- **The dashboard** says when a restore was last tried and that it worked, or what went wrong.
- **Try a restore now**, on the Snapshots page of a task, does the same at once.
- **The history** has it as a *Trial*, with the files that came back.

## Rules

- **It fetches as a real restore does**, the same way as [a restore from the remote store](restore-from-the-remote-store.md), to a temporary folder on this server. It writes nothing at the source, and the folder is removed afterwards.
- **A few files per task, chosen anew each time** from the newest snapshot on the remote store: at most 20, and at most 100 MB together. A large file is passed over while there are smaller ones.
- **Each file is compared with the snapshot here**, by its content. A file that differs, is missing or cannot be read is a failure, and is named.
- **The copy of the settings is tried as well**, when there is one: it is fetched and opened with the key that is kept here, and what it holds is counted. Nothing in it is used.
- **It is part of the monthly check**: `monthly_check: false` switches off both. The button works all the same.
- **A failure is told as one of the check is**: by email and with a notification, at once.
- **It waits for a backup** and holds one off, as a check does. It can be stopped.
- **A task without a snapshot on the remote store** says that there is nothing to try yet, and is no failure.

## Not included

- Trying whether a database dump loads, or whether an app starts with its files.
- A trial from the local store, as that is what the files are compared with.
- A setting for the number of files.

## Done when

- [ ] A trial fetches files of each task over SSH and from a folder on this server, compares them, and leaves nothing behind, also after a restart
- [ ] A file that is damaged, missing or not readable on the remote store is found and named, with a test
- [ ] A copy of the settings that does not open is found
- [ ] The dashboard and the history show the last trial, and a failure is emailed and notified
- [ ] It never writes at a source, with a test
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
