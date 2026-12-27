---
icon: lucide/cloud-download
---

# Restore from the remote store

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.10.0](../roadmap.md#v1100) | In progress | [#342](https://github.com/mark-me/mnemosynce/issues/342) | [Restore to the source](restore-to-source.md), [Browse the remote store](browse-the-remote-store.md), [Restoring files](../../user/restoring.md) |

## Why

A file or folder of the local store goes back to where it came from with two clicks. From the remote store the same takes two `rsync` commands, with the right login, key and paths. That is the case in which something has already gone wrong.

## What you see

**Restore** next to a file or folder of the remote store, with the page that a restore from the local store has:

- **From where to where**, how many files of what size, and the choice to replace the current version or to keep it beside the restored one.
- **How much room it needs** on this server for the time it takes, and how much there is.
- **The progress** in two steps: *fetching* from the remote store, and *putting back* at the source.
- **In the run history** as a restore, which says that it came from the remote store.

## Rules

- **First everything is fetched, then it is put back.** rsync does not copy from one machine to another, so the files come to a temporary folder on this server first.
- **The source changes only when everything has arrived.** When the connection drops while fetching, nothing at the source has changed.
- **The room is checked before it starts.** Without enough of it, nothing is fetched, and the message says how much is needed.
- **The temporary folder is on the local store**, or in the data folder when the local store cannot be used. It does not look like a snapshot, and it goes when the restore ends, also when that failed. What a restart left behind is removed by the next restore or backup.
- **A remote store that is a folder on this server** needs no temporary folder: it is put back directly.
- **It can be stopped while it fetches**, as nothing has changed then. Once it puts back, it finishes.
- **Everything else is as for the local store**: it checks first that it can write at the source, never deletes there, keeps permissions and times, and does not run next to a backup.
- **`before_backup` does not run.** A database dump comes back as a file; the [recipes](../../user/databases/index.md) say how to load it.

## Not included

- Putting every snapshot back on a new local drive. That is part of recovering the server, in [version 2](../roadmap.md#v200). Until then the [guide](../../user/restoring.md) has the command.
- A whole snapshot at once, as from the local store.
- Restoring to another place than the source.

## In parts

1. The engine: fetching, the room it takes, stopping and tidying up, and putting back.
2. The restore page, the progress and the run history.

## Done when

- [ ] A file and a folder go back from the remote store to a source on this server and on another machine, replacing the current version or keeping it beside
- [ ] A connection that drops while fetching leaves the source as it was, with a test
- [ ] Too little room is told before anything is fetched, and the temporary folder is gone afterwards, also after a failure or a restart
- [ ] It works while the local store cannot be used
- [ ] It can be stopped while it fetches, and never runs next to a backup of the task
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
