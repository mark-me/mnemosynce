---
icon: lucide/undo-2
---

# Restore to the source

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.9.0](../changelog.md#v090) | Released in v0.9.0: [#134](https://github.com/mark-me/mnemosynce/pull/134) | [#103](https://github.com/mark-me/mnemosynce/issues/103) | [Browse a snapshot](snapshot-browser.md), [Restoring files](../../user/restoring.md), [D2](../decisions.md#d2) |

## Why

A file found in a snapshot still has to get back to where it came from, often another machine: a download to the laptop and a copy to the server, or an `rsync` command in a shell. Mnemosynce already reaches every source over SSH; it can put a file back the way it took it, with its rights and times.

## What you see

- **Restore**, next to *Download*, on a file or folder in the [snapshot browser](snapshot-browser.md).
- **A dialog** that says exactly what will happen: from which snapshot, to which path on which machine, how many files and how large, and the choice:
    - **Replace the current version**: the files of the snapshot are written over the ones there;
    - **Keep the current version beside it**: the current file or folder is renamed first, to `<name>.before-restore-<date>`, and the snapshot's version takes its place.
- **Progress** as for a backup, on the dashboard and in the progress view, and the result in the run history, as a restore.

## Rules

- **Back where it came from**: the path in the source that the snapshot path stands for, on the machine of `dir_source`, over the same SSH login and key as the backup, with `rsync -a`: content, rights and times as in the snapshot, the owner as far as the login may set it.
- **Replace adds and overwrites, and never deletes**: a file in a folder at the source that is not in the snapshot stays. To get a folder exactly as it was, keep the current version beside it: the folder then is the snapshot's.
- **The renamed version** gets the date and time of the restore, so a second restore does not overwrite the first one's.
- **One at a time with the backups**: a restore does not start while the task backs up, and the task's next backup waits for the restore. A run is not started by a restore.
- **When it cannot write**, because the source is mounted read-only (as `/mnt/data` in `docker-compose.example.yml` is), or the SSH user may only read, nothing is changed and the message says why. A restore stopped halfway leaves the files it wrote, and says which path it was at.
- **The snapshot is not changed**, and the next backup sees the restored files as any other change.
- **`before_backup` does not run.** Putting a database dump back is not putting the database back: the [recipes](../../user/databases/index.md) say how to load a dump.

## Not included

- Restoring to another machine or another path than the source.
- Restoring from the remote store.
- Putting a whole database back from its dump.

## Decisions

- **Keep the current version beside it** renames the current version aside, so the snapshot's version is back at the path that programs use.
- **The dialog is a page of its own**, so the server counts the files before it is shown: for at most three seconds, after which it says *at least*.
- **A file or a folder, not a whole snapshot**: renaming a whole source aside is not what anyone wants by accident. Putting a whole task back stays `rsync` in a shell, as the guide shows.
- **The check before writing** runs `test -w` with `sh` on the machine of the source, on the nearest folder that exists and on a folder at the target, over the same SSH login: nothing to install there ([D2](../decisions.md#d2)). Over SSH it cannot tell a read-only mount from a user without rights, so the message names both; on a local source it says which.
- **The renamed version** gets the date and the time to the second. A second restore in the same second is refused rather than overwrite the first one's.
- **One run at a time**: a restore holds the web app's run slot, as a backup does, so any backup waits for it, not only the task's, and the task's lock, which holds off a backup of the task from the command line.
- **Restores are stored apart from the backup runs**, and shown in the run history marked *Restore*. A restore does not count as a run of the task: not in its success rate, not for the warning when backups stopped, and not in the reports.
- **Stopped halfway** is a restore that failed, or that a restart interrupted: there is no Stop button. A failed one says after how many files and at which path; an interrupted one is marked so in the history.

## Done when

- [x] A file and a folder can be put back on a local and on a remote source, replacing or keeping the current version beside it
- [x] The dialog shows the paths and the size before anything is written
- [x] A read-only source or a user without write rights gives a clear message and changes nothing
- [x] A restore and a backup of one task never run at once, and a restore shows in the run history
- [x] The restoring guide describes it
