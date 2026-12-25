---
icon: lucide/hard-drive
---

# Where the space goes

Snapshots share every unchanged file through hard links: a folder of thirty snapshots looks like thirty full copies, while a file that did not change is on the disk once. Adding up the sizes of the snapshot folders, as a file manager does, gives a number many times too large. Mnemosynce counts the real space instead.

![The space of a task: per snapshot what it added, what deleting it would free, and until when it is kept](../images/screens/space-light.webp#only-light){ .screenshot loading=lazy }
![The space of a task: per snapshot what it added, what deleting it would free, and until when it is kept](../images/screens/space-dark.webp#only-dark){ .screenshot loading=lazy }

After each backup, a step of its own, **space**, counts the task's folder on the local store, each file on the disk once. It runs after the sync, so the backup itself takes no longer than before; for a large task the counting can take a while, as it reads every file's details. When the backup did not complete, there is no new snapshot and the step is skipped. A count that fails does not make the task fail, and is not a failure the [email reports](notifications.md#email-reports) mention; the step's log says why.

## :lucide-list-checks: The space of a task

**In the task table** of the dashboard, the *Space* column shows what the task takes on the disk; its hint says what its snapshots would take as full copies. Click it for the task's page.

**On the task's page**:

- **On the disk**: what the task's folder takes, each file counted once. This is what `du -s` over the folder says.
- **As full copies**: what the snapshots would take if each were a full copy, and below it what the hard links save.
- **Local store**: the free space of the file system the store is on, which other data may share.
- Per snapshot, newest first:

| Column | What it means |
|--------|---------------|
| **Added** | The files that were new or changed since the snapshot before: the space that backup took. Counted oldest first, so a file is counted for the first snapshot that holds it |
| **Freed when deleted** | The files no other snapshot holds. A file that is also linked from elsewhere, such as from another task's folder, would stay on the disk, so it is not counted |
| **Kept** | The [retention](retention.md) rules that keep it, *Yearly*, *Monthly*, *Weekly*, *Daily*, and the last day they do. *Goes at the next backup* means no rule keeps it any more |

The figures are those of the last count, after the task's last backup; the page says when that was. Below them, the same figures for [the remote store](#the-remote-store).

## :lucide-hard-drive: The local store

Each count also writes down the size and free space of the file system the local store is on. After a move to another disk, the pace starts over. The **Local store** card on the dashboard shows:

- the free space, and the size of the file system;
- a bar with what the backups take, the tasks in the configuration together, and what other data on the same file system takes;
- how fast it fills: a straight line through the free space of the counts of the last 30 days, so the space retention frees now and then is taken into account, and at that pace about when it is full. Until the counts cover two days, the card says there is not enough history yet; when the free space does not go down, that it is not filling up.

The other data counts too: it fills the same disk, and a store that is full makes backups fail, whatever filled it.

When the store would be full within `store_warning_days` (two weeks by default; see [the configuration](configuration.md#top-level-fields)), the dashboard shows a red warning, and Mnemosynce emails `email_report` and, when it is set and different, `email_admin`, and sends a [notification](notifications.md#how-you-hear-that-something-is-wrong) when that is set: once when the warning begins, every three days while it lasts, and once when the store has room again. It checks every hour, as for [a backup that stopped](monitoring.md#a-backup-that-stopped), and needs the web app to run.

## :lucide-server: The remote store

After a sync that succeeded, the space step also counts the task's folder on the remote store: over SSH, with the tools that are on the remote server (`df`, `du`, `find` and `ls`, which every Linux and BusyBox system has), or directly when `dir_backup_remote` is a local path. When the sync did not succeed there is nothing new to count, and the task's page keeps the figures of the last count.

**On the task's page**, under *On the remote store*, the same figures as for the local store: what the task takes, as full copies, the free space, and per snapshot what it added, what deleting it would free, and how long the retention keeps it (the sync mirrors the local snapshots, so the same rules apply). A file that is linked twice within one snapshot, which only happens when the source has hard links of its own, is not counted as freed on the remote store.

**What it could not count** is listed in a yellow box above them, with the reason, such as a remote server that could not be reached, or a tool that is missing there; a dash marks each figure that is missing. This never makes the step or the task fail, and is not in the [email reports](notifications.md#email-reports).

**On the dashboard**, a **Remote store** card next to the local one, with its free space, what the backups and other data take, its pace, and about when it is full, worked out as for [the local store](#the-local-store), from the counts of the remote store. When the last count of a task missed a figure, the card names the task, with a link to its page. The warning and its emails work as for the local store, with the same `store_warning_days`, on their own: the subject says *Remote backup store*.
