---
icon: lucide/folder-search
---

# Browse the remote store

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.10.0](../roadmap.md#v1100) | In progress | [#341](https://github.com/mark-me/mnemosynce/issues/341) | [Browse a snapshot](snapshot-browser.md), [Restore from the remote store](restore-from-the-remote-store.md), [Restoring files](../../user/restoring.md) |

## Why

The second copy is there for the day the first one is gone. On that day the web UI shows nothing: it only knows the local store. Finding a file on the remote store takes `ssh` and `rsync` on the command line, at the moment you can least use a puzzle. It also shows only then whether the copy holds what you expect.

## What you see

On the Snapshots page of a task, a choice between **Local store** and **Remote store**, as on the space page:

- **The snapshots there**, newest first, with a badge for one that is on the remote store only, and one for a [pinned](pin-a-snapshot.md) one.
- **The folders of a snapshot**, as for the local store: folders first, then files, with their size and when they were last changed.
- **Download** a file as it is, or a folder as a zip archive.
- **On the [space page](one-space-table.md)**, a snapshot of the remote store links to its files too.
- **When the local store cannot be used**, such as a drive that is not mounted, the page says so and offers the remote store.

## Rules

### Looking

- **It connects only when you choose the remote store**, so the page opens as fast as now and a machine that is off does not hold it up.
- **It only reads.** Nothing on the remote store changes.
- **It needs what the sync needs**: SSH and rsync there, with the same login and key. Nothing is installed.
- **Only complete snapshots are shown**, the folders with a date. That includes the ones an earlier local store sent, which this one does not know.
- **A remote store that is a folder on this server**, such as a second drive, works the same, without SSH.
- **It is looked up once per page.** Going back shows what was there without asking again, and at most three looks go on at a time.
- **When it cannot be reached**, the page says why, with a link to the connection test, and what was on the page stays.
- **A folder that answers slowly** shows that it is being read, and can be left. After a time limit the page says that it took too long.

### What is in a snapshot

- **The same limits as for the local store**: a link is shown and not followed, a file the login may not read is marked, and of a large folder the first 5,000 entries are shown.
- **A path never leads outside the snapshot**, whatever is asked in the address.
- **A download is sent while it is read**, so it needs no room on this server. What could not go into an archive is listed in it, with the reason.
- **A download that breaks off** is not taken for a whole one: the browser shows that it failed.

## Not included

- Finding a file in all snapshots, comparing two, and the chart of what each added. They walk every snapshot, which takes long over SSH.
- The tasks that are on the remote store and not in the configuration. Taking those over belongs to [version 2](../roadmap.md#v200).
- Removing a snapshot there.

## In parts

1. The engine: which snapshots there are, and what is in a folder.
2. The Snapshots page, the folders and the link from the space page.
3. Downloading.

## Done when

- [ ] The Snapshots page shows the snapshots of a task on the remote store, over SSH and in a folder on this server, without a local store too
- [ ] Folders open, and a file and a folder download, with names that have spaces, quotes and other signs
- [ ] A path cannot lead outside the snapshot, and a link is not followed, with a test
- [ ] A machine that is off, refuses the key or answers slowly gives a clear message, and holds up no other page
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
