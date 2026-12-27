---
icon: lucide/hard-drive
---

# Where the space goes

Snapshots share every file that did not change: a folder of thirty snapshots looks like thirty full copies, while such a file is on the disk only once. (This is done with *hard links*: several names for one file.) Adding up the sizes of the snapshot folders, as a file manager does, gives a number many times too large. Mnemosynce counts the real space instead.

![The space of a task: per snapshot what it added, what deleting it would free, and until when it is kept](../images/screens/space-light.webp#only-light){ .screenshot loading=lazy }
![The space of a task: per snapshot what it added, what deleting it would free, and until when it is kept](../images/screens/space-dark.webp#only-dark){ .screenshot loading=lazy }

After each backup, a step of its own, **space**, counts the task's folder on the local store, each file on the disk once. It runs after the sync, so the backup itself takes no longer than before; for a large task the counting can take a while, as it reads every file's details. When the backup did not complete, there is no new snapshot and the step is skipped. A count that fails does not make the task fail, and is not a failure the [email reports](notifications.md#email-reports) mention; the step's log says why.

## :lucide-list-checks: The space of a task

**In the task table** of the dashboard, the *Space* column shows what the task takes on the disk; its hint says what its snapshots would take as full copies. Click it for the task's page.

**On the task's page** you choose at the top which store you see, the **Local store** or the **Remote store**. It opens with the local one. For the store you chose it shows:

- **On the disk**: what the task's folder takes, each file counted once.
- **As full copies**: what the snapshots would take if each were a full copy, and below it what sharing the files saves.
- **Local store** or **Remote store**: the free space of the disk the store is on, which other data may share.
- Per snapshot, newest first:

| Column | What it means |
|--------|---------------|
| **Added** | The files that were new or changed since the snapshot before: the space that backup took. Counted oldest first, so a file is counted for the first snapshot that holds it |
| **Freed when deleted** | The files no other snapshot holds. A file that is also linked from elsewhere, such as from another task's folder, would stay on the disk, so it is not counted |
| **Kept** | The [retention](retention.md) rules that keep it, *Yearly*, *Monthly*, *Weekly*, *Daily*, and the last day they do. *Goes at the next backup* means no rule keeps it any more. *Pinned* means it stays until you [unpin](retention.md#pin-a-snapshot) it |

A large file that takes much of it because it changes every day is named above the snapshots, with what its copies take: see [large files that keep changing](large-files.md#on-the-space-page).

The figures are those of the last count, after the task's last backup; the page says when that was. A store that has not been counted yet says when it will be. What is different for the remote store is [below](#the-remote-store).

## :lucide-hard-drive: The local store

Each count also writes down the size and the free space of the disk the local store is on. After a move to another disk, the pace starts over. The **Local store** card on the dashboard shows:

- the free space, and the size of the disk;
- a bar with what the backups take, the tasks in the configuration together, and what other data on the same disk takes;
- how fast it fills, worked out from the free space over the last 30 days, and at that pace about when it is full. The space that comes free when old snapshots are removed is taken into account. Until the counts cover two days, the card says there is not enough history yet; when the free space does not go down, that it is not filling up.

The other data counts too: it fills the same disk, and a store that is full makes backups fail, whatever filled it.

When the store would be full within `store_warning_days` (two weeks by default; see [the configuration](configuration.md#top-level-fields)), the dashboard shows a red warning, and Mnemosynce emails `email_report` and, when it is set and different, `email_admin`, and sends a [notification](notifications.md#how-you-hear-that-something-is-wrong) when that is set: once when the warning begins, every three days while it lasts, and once when the store has room again. It checks every hour, as for [a backup that stopped](monitoring.md#a-backup-that-stopped), and needs the web app to run.

## :lucide-server: The remote store

After a sync that succeeded, the space step also counts the task's folder on the remote store: it logs in there and uses tools that every Linux system has. When the sync did not succeed there is nothing new to count, and the task's page keeps the figures of the last count.

**On the task's page**, under **Remote store**, the same figures as for the local store: what the task takes, as full copies, the free space, and per snapshot what it added, what deleting it would free, and how long the retention keeps it (the sync mirrors the local snapshots, so the same rules apply). A date opens [its files there](restoring.md#looking-on-the-remote-store). A file that is linked twice within one snapshot, which only happens when the source has hard links of its own, is not counted as freed on the remote store.

![The space of a task on the remote store, with what could not be counted above the figures](../images/screens/space-remote-light.webp#only-light){ .screenshot loading=lazy }
![The space of a task on the remote store, with what could not be counted above the figures](../images/screens/space-remote-dark.webp#only-dark){ .screenshot loading=lazy }

**What it could not count** is listed in a yellow box above them, with the reason, such as a remote server that could not be reached, or a tool that is missing there; a dash marks each figure that is missing. While you look at the local store, a :lucide-triangle-alert: on the button **Remote store** says that something is missing there. This never makes the step or the task fail, and is not in the [email reports](notifications.md#email-reports).

**On the dashboard**, a **Remote store** card next to the local one, with its free space, what the backups and other data take, its pace, and about when it is full, worked out as for [the local store](#the-local-store), from the counts of the remote store. When the last count of a task missed a figure, the card names the task, with a link to its page that opens with the remote store. The warning and its emails work as for the local store, with the same `store_warning_days`, on their own: the subject says *Remote backup store*.
