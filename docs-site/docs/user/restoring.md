---
icon: lucide/archive-restore
---

# Restoring from a backup

Mnemosynce stores backups as **plain directories**. Each snapshot is a complete, browsable copy of your source at the time it was taken — no proprietary format, no special tool needed to read it. You restore with `rsync` or `cp`, the same tools that created the backup, or [browse a snapshot in the web UI](#browsing-a-snapshot-in-the-web-ui) and download what you need.

## Understanding the snapshot layout

Each task gets its own subdirectory under `dir_backup_local`, with one dated folder per snapshot:

```
/mnt/backup/local/
└── ServerData/               ← task name
    ├── 2026-04-14/           ← each date is a complete snapshot
    ├── 2026-04-15/
    ├── 2026-04-16/
    ├── 2026-04-17/
    ├── 2026-04-18/
    ├── 2026-04-19/
    └── 2026-04-20/           ← most recent
```

Snapshots appear complete because unchanged files are stored as **hard links** to the previous snapshot rather than copies. This means:

- You can browse any snapshot as a normal directory and see all files.
- Copying from a snapshot gives you real, independent files — the hard links are transparent.
- Deleting one snapshot does not affect files in any other snapshot.
- A change to only the permissions or the owner of a file shows in the snapshots made after it; the earlier ones keep the permissions and owner the file had then.

While a backup runs, it writes to a folder named `.in-progress-<date>` in the task folder, and only when it completed does that folder get the date. A dated folder is therefore always a complete snapshot; never restore from `.in-progress-<date>`. A backup that fails or is stopped leaves the snapshots as they were: the newest dated folder is the last backup that completed, and the next backup removes what was left; see [when a backup is cut short](monitoring.md#when-a-backup-is-cut-short). For a moment, a second backup on the same day renames the day's earlier snapshot to `.replaced-<date>` while the new one takes its name.

!!! note "Snapshots made before 0.6.0"
    Before 0.6.0 a backup updated the dated folder itself, so a backup that was stopped halfway left a mix of old and new files under its date. A snapshot whose date has a failed or missing run in the [run history](monitoring.md#full-history) may be one; restore from the snapshot before it if in doubt.

---

## Browsing a snapshot in the web UI

**Navigation → :lucide-folder-open: Snapshots**, or the folder button of a task on the dashboard, shows the snapshots of the local store, without a shell on the server:

![The snapshots of a task, with finding a file, comparing two snapshots and what each snapshot added above them](../images/screens/snapshots-light.webp#only-light){ .screenshot loading=lazy }
![The snapshots of a task, with finding a file, comparing two snapshots and what each snapshot added above them](../images/screens/snapshots-dark.webp#only-dark){ .screenshot loading=lazy }

1. **Pick a task**: the tasks in your configuration, each with its number of snapshots and the newest.
2. **Pick a snapshot**: the task's snapshots, newest first, with what each backup added where it was counted (see [where the space goes](monitoring.md#where-the-space-goes)), and how long the [retention policy](configuration.md#retention-policy) keeps it: the rules that keep it and until when, or *Goes at the next backup*. A date on the [space page](monitoring.md#where-the-space-goes) of a task leads here too.
3. **Walk its folders**, as in a file manager: folders first, then files, with their size and when they were last changed. The path bar goes back up, and the snapshot button at the top opens the same folder in another snapshot.

**:lucide-file-archive: Download** a file as it is, or a folder, a whole snapshot included, as a zip archive. The archive is sent while it is written, so it starts at once and needs no room on the server, also for a folder of many gigabytes. Its files are stored as they are, not compressed. A zip archive keeps neither the owner nor the permissions of the files; to put files back with those, [restore them where they came from](#putting-a-file-back-where-it-came-from).

Only the snapshots are shown: never the `.in-progress-` or `.replaced-` folder of a run, so whatever you pick is a complete snapshot. Nothing you do here changes a snapshot.

- **A symbolic link** is shown with where it points, and is never followed: it does not download, and is not in an archive.
- **A file Mnemosynce may not read** is marked *Cannot be read*, and does not download.
- **What is left out of an archive**, such as a link or a file that cannot be read, is listed with the reason in `NOT-INCLUDED.txt` in the archive.
- **A folder with more than 5,000 entries** shows the first 5,000; the whole folder still downloads as an archive.
- **Two folders** can download at once; a third waits until one is done. A file can always download.

### The size of the snapshots

**:lucide-chart-bar: What each snapshot added**, above the list of a task's snapshots, says how much came in with the daily, weekly, monthly and yearly ones. Click it to open the chart, which shows which snapshots are the large ones; your browser remembers whether it was open. It is there once the space was counted, after a backup.

![What each snapshot added, a bar per snapshot in the colour of the rule that keeps it, with the total per rule](../images/screens/snapshot-chart-light.webp#only-light){ .screenshot loading=lazy }
![What each snapshot added, a bar per snapshot in the colour of the rule that keeps it, with the total per rule](../images/screens/snapshot-chart-dark.webp#only-dark){ .screenshot loading=lazy }

- **The length** of a bar is what the snapshot added: the files that were new or changed since the snapshot before it, as in the *Added* column. A weekly or monthly bar is often longer than a daily one, as it covers the changes of more days.
- **The colour** is the [rule](configuration.md#retention-policy) that keeps the snapshot. When more than one does, it is the one that keeps it longest.
- **Point at a bar**, tap it or go to it with Tab for its other figures: its size as a full copy, what deleting it would free, and until when it is kept.
- **The oldest snapshot** holds everything for the first time. When its bar is more than three times as long as the next one, it is cut off, with a gap across it, so the others can still be told apart; the size next to it is the whole size.
- **The totals**, next to the title, are what the snapshots of each rule added together. It is not what you would win without that rule: later snapshots share the files. What deleting one snapshot frees is with its bar, and on the [space page](monitoring.md#where-the-space-goes).

The figures are those of the last count. A snapshot made since then says *Not counted yet*.

### Finding a file

When you do not know which snapshot still has a file, or when it changed, **:lucide-search: Find a file in all snapshots** on a task's snapshot list searches every snapshot of the task for files whose name holds what you type, such as `invoice` or `.xlsx`; upper and lower case do not matter.

![A file found in all snapshots: its versions, and the snapshots that hold each](../images/screens/find-light.webp#only-light){ .screenshot loading=lazy }
![A file found in all snapshots: its versions, and the snapshots that hold each](../images/screens/find-dark.webp#only-dark){ .screenshot loading=lazy }

Each file found is listed with its path and its **versions**: the snapshots that hold the same file, such as *2026-03-01 to 2026-04-17*, with its size and when it was last changed, a link to its folder in the last of those snapshots, and a download. A new version starts where the file changed: its content, but also only its permissions or owner, as a snapshot then holds a new copy of it. A file that was gone from a snapshot and came back starts a new range too.

The search walks the snapshots oldest first, and the results grow as it goes: a file found in the first snapshot gets its later versions as the newer snapshots are searched. On a large task that takes a while; **:lucide-square: Stop** ends it, and keeps what was found.

- Only files are found, not folders or symbolic links, and only in complete snapshots.
- At most 1,000 files are listed; when more match, the search says how many more, so you can give more of the name.
- One search runs at a time.

### What changed between two snapshots

To see when a folder lost its files, or what a backup picked up that made it so large, **What changed between two snapshots** on a task's snapshot list compares two of them, by default the newest and the one before it. Any two can be compared; the older one is always *From*.

![What changed between two snapshots: added, changed and removed, by folder](../images/screens/changes-light.webp#only-light){ .screenshot loading=lazy }
![What changed between two snapshots: added, changed and removed, by folder](../images/screens/changes-dark.webp#only-dark){ .screenshot loading=lazy }

The **:lucide-arrow-left-right: Changes** page shows:

- **Added**, **changed** and **removed**: the number of files and their size, for a changed file its size now.
- **By folder, largest first**: the changes counted per folder, and the files in the compared folder itself. Click a folder to compare only that folder; **Only the folder** at the top does the same for any path, such as `photos/2026`, and the path bar goes back up.
- **The files** of each group, with links to their folder **before** and **after**, and to their **history**, which [finds the file](#finding-a-file) in all snapshots; a symbolic link has no history, as finding looks for files only.

A file is **changed** when the newer snapshot holds a new copy of it: when its content changed, and also when only its permissions or owner did, which the list marks as *rights or owner only*. A symbolic link is changed when it points elsewhere. A file that became a folder, or the other way round, is removed and added.

The comparison walks both snapshots when you ask for it, so for a whole large task it takes a while; the page says how far it is, and **Stop** ends it. Nothing is kept: comparing again walks them again. At most 2,000 files are listed per group, all of them counted; open a folder to see its own. A comparison and a search for a file do not run at the same time.

### Putting a file back where it came from

**:lucide-rotate-ccw: Restore**, the button next to a file or folder, or **:lucide-rotate-ccw: Restore this folder** above a folder, puts it back in the task's source: the same path the snapshot holds it at, on the same machine, over the same SSH login and key as the backup. It is copied with `rsync -a`, as the backup took it: its content, permissions and times, and the owner as far as the login may set it.

![Restoring a folder of a snapshot to its source, with the choice what to do with the current version](../images/screens/restore-light.webp#only-light){ .screenshot loading=lazy }
![Restoring a folder of a snapshot to its source, with the choice what to do with the current version](../images/screens/restore-dark.webp#only-dark){ .screenshot loading=lazy }

The **Restore** page says exactly what will happen before anything is written: from which snapshot and path, to which path on which machine, and how many files of what size. On a large folder it counts for a few seconds, and then says *at least*. Then choose what happens to the current version:

- **Replace it**: the files of the snapshot are written over the ones there. A file in the folder that is not in the snapshot stays; nothing is deleted.
- **Keep it beside the restored one**: the current file or folder is renamed first, to `<name>.before-restore-<date>-<time>`, such as `invoice.pdf.before-restore-2026-12-20-143005`, and the snapshot's version takes its place, a folder exactly as it was. Use this to get a folder back as it was, without the files added since.

A file whose folders are gone gets them back. The restore then shows in the dashboard's card and in the [progress view](monitoring.md#progress-view), with the files done of how many, and goes into the [run history](monitoring.md#full-history), marked *Restore*, with what it did or why it failed.

- **It checks first that it can write there.** When the source is mounted read-only, such as a Docker volume that ends in `:ro`, or the SSH user may only read, nothing is changed, and the message says which folder it cannot write to. To restore to such a source, mount it writable, or give the user write access, for as long as you need it.
- **One run at a time.** A restore does not start while a backup or another restore runs, and a scheduled backup waits until the restore has finished. A backup of the task started from the command line holds off a restore of it too.
- **A restore that fails halfway** leaves the files it already wrote, and says at which path it stopped. Running it again finishes it: files that are the same already are not written again.
- **The snapshot is not changed.** The next backup sees the restored files as any other change.
- **A whole snapshot** is not restored from here: to put a whole task back, use [`rsync`](#restore-an-entire-task-to-its-original-location). Restoring to another path or machine, or from the remote store, is done with `rsync` as well.

!!! warning "A database dump comes back as a file"

    A dump put back is a file, not the database: the task's `before_backup` command does not run. Load the dump into the database yourself; the [recipes](databases/index.md) say how for each database.

---

## Choosing which snapshot to restore from

The [retention policy](configuration.md#retention-policy) keeps snapshots at daily, weekly, monthly, and yearly granularity. To find the right point in time, list the available snapshots:

```bash
ls /mnt/backup/local/ServerData/
```

```
2026-03-01   2026-03-31   2026-04-06   2026-04-13   2026-04-14
2026-04-15   2026-04-16   2026-04-17   2026-04-18   2026-04-19
2026-04-20
```

Pick the date that represents the state you want to restore to. The most recent is always the rightmost when sorted alphabetically.

---

## Restoring files

### Restore a single file or directory

A snapshot holds what is in the task's `dir_source`: for a task with `dir_source: /mnt/data`, the file `/mnt/data/documents/report.pdf` is `documents/report.pdf` in each snapshot. Navigate directly into the snapshot and copy what you need:

```bash
cp /mnt/backup/local/ServerData/2026-04-19/documents/report.pdf \
   /mnt/data/documents/report.pdf
```

Or copy an entire subdirectory:

```bash
cp -a /mnt/backup/local/ServerData/2026-04-19/projects/ \
      /mnt/data/projects-restored/
```

The paths here are those Mnemosynce sees; in Docker, on the host, use the host's folders of the same mounts.

The `-a` flag preserves permissions, timestamps, and ownership.

### Restore an entire task to its original location

Use `rsync` to push the snapshot back to the source — this is the mirror image of the original backup command:

```bash
rsync -az --delete \
  /mnt/backup/local/ServerData/2026-04-19/ \
  /mnt/data/
```

!!! warning "--delete will remove files added after the snapshot date"
    The `--delete` flag makes the destination exactly match the snapshot, including removing anything that did not exist on that date. Omit it if you only want to add or update files without removing anything.

### Restore to a remote source machine

If the original source was a remote machine (`user@desktop:/home/user`), restore over SSH the same way:

```bash
rsync -az /mnt/backup/local/DesktopHome/2026-04-19/ \
      user@desktop:/home/user/
```

---

## Restoring from the remote store

If the local backup drive is lost or damaged, restore from the remote store (`dir_backup_remote`) instead. The remote location has the same directory structure, and there too a dated folder is always a complete snapshot: the sync sends a snapshot to `.in-progress-<date>` and gives it the date only when it arrived completely.

!!! tip "A new local drive"
    A backup to a new, empty drive leaves the older snapshots on the remote store as they are. They stay there until you remove them yourself: the retention only removes what this local store sent. To have them on the new drive as well, copy the task folders back before the first backup, with `rsync -aH` so that unchanged files stay shared.

```bash
docker exec mnemosynce rsync -az \
  -e "ssh -F /data/ssh/ssh_config" \
  user@backup-host:/mnt/backup/remote/ServerData/2026-04-19/ \
  /mnt/backup/restore/ServerData/
```

It runs in the container, with the SSH settings Mnemosynce writes for its sync (`-F /data/ssh/ssh_config`): the key of the remote store, made in the web UI or mounted, and its trusted host key. It copies to a writable folder of a mount, here `/mnt/backup/restore/`, from where you put the files back as above. Without Docker, give the same `-F` with the `ssh/ssh_config` of the data folder.

---

## Checking a snapshot

A run that succeeded says a backup was written, not that it can be read back. A disk can lose a bit years later, and a file can be damaged on the way to the remote store. A check reads every file of a snapshot again and compares it with another copy, so you find a damaged file before you need it.

![The result of a monthly check that found a file that differs on the remote store](../images/screens/check-light.webp#only-light){ .screenshot loading=lazy }
![The result of a monthly check that found a file that differs on the remote store](../images/screens/check-dark.webp#only-dark){ .screenshot loading=lazy }

On the **Snapshots** page of a task, **:lucide-shield-check: Check** next to a snapshot offers two choices:

- **Against the remote store**: the snapshot here against the same snapshot on the remote store, file by file. Only a snapshot that was sent to the remote store completely can be checked this way; for one that was not, the choice is greyed out.
- **Against the source**: the snapshot against the source as it is now, leaving out the task's current `excludes`.

The check compares checksums with rsync (`--checksum --dry-run`): each side reads its own files, and only checksums travel over the network. It finds content that differs also when the size and time are the same, and it writes nothing: not to the snapshot, the remote store or the source. Rights, owners and times are not compared, only names, content, and where a link points.

!!! tip "A file the check found"

    Nothing is repaired: the check names each file. Put a good copy back by [restoring](#putting-a-file-back-where-it-came-from) it, from a snapshot that checked well or from the source, and check the disk the damaged copy was on.

What it finds, by kind:

| Kind | Against | Means | A fault |
| ---- | ------- | ----- | ------- |
| **Missing** | remote store | in the snapshot, not on the remote store | yes |
| **Extra** | remote store | on the remote store, not in the snapshot | yes |
| **Different** | remote store | on both, with another content | yes |
| **Damaged** | source | the same size and time as in the source, another content: one of the two copies is damaged | yes |
| **Changed** | source | changed in the source since the backup | no |
| **Added** | source | made in the source since the backup | no |
| **Removed** | source | removed from the source since the backup | no |

Against the source, a file that changed after the backup differs, as it should; only a file whose content differs while its size and time do not is a fault. A file the check cannot read counts as different: it does not pass.

- **It runs as a run.** The check shows in the dashboard's card and in the [progress view](monitoring.md#progress-view), with the files read of how many. It does not start while a backup, a restore or another check runs, and a scheduled backup waits until it has finished. A backup of the task started from the command line holds it off too.
- **It reads everything**, so a check of a large task takes as long as reading it from disk. **:lucide-square: Stop the check** in the progress view ends it; nothing has to be undone.
- **The result** goes into the [run history](monitoring.md#full-history), marked *Check*, with the files and bytes read. The *Checked* column of the Snapshots page shows the last check of each snapshot; click it for the result, with each difference by path. At most 1,000 differences are listed, faults first, all of them counted.

### The monthly check

On the first night of each month, Mnemosynce checks the newest snapshot of each task that was sent to the remote store, against the remote store. It starts at the first whole hour from 01:00 to 05:00 at which no backup is scheduled, and when a backup runs all the same, it waits for it. A task with no snapshot on the remote store yet gets its newest snapshot checked, which then says it was not sent.

To switch it off, set `monthly_check: false` in the [configuration](configuration.md#monthly-check).

### Emails

A check that finds a fault is emailed at once, to `email_report`, with `email_admin` in copy, listing the first 50 differences, and gives a [notification](monitoring.md#how-you-hear-that-something-is-wrong) when that is set. So is a monthly check that could not be done, such as when the remote store could not be reached. Every check, emailed or not, is also listed in the next [report after a run](monitoring.md#email-reports), and with `email_when: weekly` in the [weekly summary](monitoring.md#the-weekly-summary). A check you stopped is not emailed.

---

## Browsing a snapshot inside Docker

If Mnemosynce runs in Docker and your backup volume is mounted at `/mnt/backup`, you can browse a snapshot from outside the container without stopping it:

```bash
ls /mnt/backup/local/ServerData/2026-04-19/
```

The volume is a normal filesystem directory — no need to exec into the container.

---

## What is not in the backup

Files matched by the `excludes` patterns in your `backup_config.yml` were never copied and cannot be restored. Check your configuration if an expected file is missing from a snapshot.
