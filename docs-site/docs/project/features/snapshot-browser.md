---
icon: lucide/folder-search
---

# Browse a snapshot, and find a file

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.9.0](../changelog.md#v090) | Released in v0.9.0: [#131](https://github.com/mark-me/mnemosynce/pull/131), [#132](https://github.com/mark-me/mnemosynce/pull/132) | [#102](https://github.com/mark-me/mnemosynce/issues/102) | [Restoring files](../../user/restoring.md), [D1](../decisions.md#d1) |

## Why

Getting a file back now means a shell on the server: find the task folder, pick a dated folder, walk to the file and copy it. That is the moment someone needs it to be easy: a file is gone, and they want it back. And when they do not know when it was last there, they have to look through the snapshots one by one.

## What you see

- **A Snapshots page**, with a task and a date to pick: the dates are the task's snapshots, newest first, with the size the backup added that day where it is known.
- **The folders of the snapshot**, to walk through as in a file manager: name, size and modification time, folders first, with a path bar to go back up.
- **Download**: a file as it is, a folder as a zip archive.
- **Find a file**: a name, or part of one, searched in all snapshots of the task. Each file found is listed with its path and the dates it was there, such as *2026-03-01 to 2026-04-17*, and each version (a change in content) as a range of its own, with a link to that snapshot.
- **A link from the dashboard**: each task leads to its snapshots.

## Rules

- **Read only.** Browsing, downloading and finding change nothing in the snapshots.
- **Only snapshots**: the dated folders of the local store. `.in-progress-` and `.replaced-` folders are not shown, so only a complete snapshot can be picked.
- **Inside the snapshot only**: a path cannot leave the snapshot folder, and a symbolic link is shown as a link, not followed.
- **A large folder** is streamed as it is zipped: nothing is copied to a temporary folder first, and a download of many gigabytes neither fills the disk nor waits for the archive to be ready.
- **A file that cannot be read** (by its rights) is shown, marked, and left out of an archive with a note in it, instead of failing the download.
- **Finding** walks the snapshots, so on a large task it takes a while: results appear as they are found, and it can be stopped. Snapshots share unchanged files as hard links; a file that is the same file in several snapshots is one version.
- **The login** is the one the web UI has; a download needs it too.

## Not included

- The remote store: when the local store is lost, the [restoring guide](../../user/restoring.md#restoring-from-the-remote-store) still applies.
- A preview of files' contents.
- Searching inside files.
- Putting a file back on its source; that is [restoring to the source](restore-to-source.md).

## Decisions

- **A folder downloads as a zip**, which opens everywhere without an extra program. Rights and owner are not in it; [restoring to the source](restore-to-source.md) keeps them.
- **Built in two parts**: browsing and downloading first, then finding a file.
- **The files in a zip are stored, not compressed**, so the archive streams as fast as the disk reads, and photos and videos, which most backups hold, would not get smaller anyway.
- **Two archives at a time**: each download holds one of the web app's threads for as long as it lasts, and the progress view needs threads too. A third gets *429 Too Many Requests*; a single file is not limited.
- **A folder shows its first 5,000 entries**, with the number there are.
- **The tasks are those of the configuration**: a folder in the local store that is not a task, such as of a task that was removed, is not shown.
- **Finding looks for files whose name holds the text**, case ignored: not folders, whose copies in the snapshots are never the same folder, and not links.
- **A version is the same file on the disk**, the same inode, in snapshots that follow each other. A change of rights or owner only is a new version too, as the backup then stores a new copy; a file gone for a snapshot and back starts a new range.
- **The results are sent as they are found**, after each snapshot, as NDJSON that the page reads; stopping the request ends the search.
- **At most 1,000 files are followed**, the others counted, and **one search runs at a time**, as each holds one of the web app's threads for as long as it walks.

## Done when

- [x] A task and a snapshot can be picked, and its folders walked
- [x] A file downloads as it is, a folder as a zip, streamed
- [x] Finding a name in all snapshots shows each version with the dates it was there
- [x] No path, link or name leads outside the snapshot, checked by a test
- [x] The restoring guide describes it, next to the commands
