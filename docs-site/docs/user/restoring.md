---
icon: lucide/archive-restore
---

# Snapshots and restoring

A snapshot is an **ordinary folder** with a complete copy of your files as they were at the time of the backup. You need no special program to read it. The easiest way to get files back is to [browse a snapshot in the web UI](#browsing-a-snapshot-in-the-web-ui) and download or restore what you need; you can also copy them yourself.

## :lucide-folder-tree: Understanding the snapshot layout

Each task has its own folder in the local store (`dir_backup_local`), with a folder per snapshot, named after its date:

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

A file that did not change is on the disk once, and shows in every snapshot that holds it, through a **hard link**: a second name for the same file. So a snapshot is complete and still takes little space. This means:

- You can open any snapshot as a normal folder and see all files.
- What you copy out of a snapshot is a file of its own; changing it does not change the snapshot.
- Deleting one snapshot does not affect files in any other snapshot.
- A change to only the permissions or the owner of a file shows in the snapshots made after it; the earlier ones keep the permissions and owner the file had then.

While a backup runs, it writes to a folder named `.in-progress-<date>` in the task folder, and only when it completed does that folder get the date. A dated folder is therefore always a complete snapshot; never restore from `.in-progress-<date>`. A backup that fails or is stopped leaves the snapshots as they were: the newest dated folder is the last backup that completed, and the next backup removes what was left; see [when a backup is cut short](monitoring.md#when-a-backup-is-cut-short). For a moment, a second backup on the same day renames the day's earlier snapshot to `.replaced-<date>` while the new one takes its name.

!!! note "Snapshots made before 0.6.0"
    Before 0.6.0 a backup updated the dated folder itself, so a backup that was stopped halfway left a mix of old and new files under its date. A snapshot whose date has a failed or missing run in the [run history](monitoring.md#full-history) may be one; restore from the snapshot before it if in doubt.

## :lucide-folder-open: Browsing a snapshot in the web UI

**Navigation → :lucide-folder-open: Snapshots**, or the folder button of a task on the dashboard, shows the snapshots of the local store. Those of the second copy are [a click away](#looking-on-the-remote-store).

![The snapshots of a task, each with its menu, below finding a file, comparing two snapshots and what each snapshot added](../images/screens/snapshots-light.webp#only-light){ .screenshot loading=lazy }
![The snapshots of a task, each with its menu, below finding a file, comparing two snapshots and what each snapshot added](../images/screens/snapshots-dark.webp#only-dark){ .screenshot loading=lazy }

1. **Pick a task**: the tasks in your configuration, each with its number of snapshots and the newest.
2. **Pick a snapshot**: the task's snapshots, newest first, with what each backup added where it was counted (see [where the space goes](space.md)), and how long the [retention policy](retention.md) keeps it: the rules that keep it and until when, or *Goes at the next backup*. In its menu you can [pin](retention.md#pin-a-snapshot) it, so it stays. A date on the [space page](space.md) of a task leads here too.
3. **Walk its folders**, as in a file manager: folders first, then files, with their size and when they were last changed. The path bar goes back up, and the snapshot button at the top opens the same folder in another snapshot.

**:lucide-file-archive: Download** a file as it is, or a folder, a whole snapshot included, as a zip archive. A whole snapshot also downloads from its menu, **:lucide-ellipsis:**, in the list of snapshots. The archive is sent while it is written, so it starts at once and needs no room on the server, also for a folder of many gigabytes. Its files are stored as they are, not compressed. A zip archive keeps neither the owner nor the permissions of the files; to put files back with those, [restore them where they came from](#putting-a-file-back-where-it-came-from).

Only the snapshots are shown: never the `.in-progress-` or `.replaced-` folder of a run, so whatever you pick is a complete snapshot. Nothing you do here changes a snapshot.

- **A symbolic link** is shown with where it points, and is never followed: it does not download, and is not in an archive.
- **A file Mnemosynce may not read** is marked *Cannot be read*, and does not download.
- **What is left out of an archive**, such as a link or a file that cannot be read, is listed with the reason in `NOT-INCLUDED.txt` in the archive.
- **A name that no address can hold**, such as one of an old camera that is not UTF-8 or one with a backslash, has no button of its own: it comes with the zip archive of its folder. A sign that is not known shows as `�`.
- **A folder with more than 5,000 entries** shows the first 5,000; the whole folder still downloads as an archive.
- **Two folders** can download at once; a third waits until one is done. A file can always download.

### Looking on the remote store

**Remote store**, above the snapshots of a task, shows what is in the second copy: whether it holds what you expect, and where to find a file when the local store is gone. You open the snapshots and their folders the same way.

![The snapshots of a task on the remote store, with one that is pinned and one that is only there](../images/screens/snapshots-remote-light.webp#only-light){ .screenshot loading=lazy }
![The snapshots of a task on the remote store, with one that is pinned and one that is only there](../images/screens/snapshots-remote-dark.webp#only-dark){ .screenshot loading=lazy }

- **It connects only when you choose it.** The page opens at once, and then says that it is looking. It needs nothing but what the sync uses: the same login and key, and `rsync` there.
- **Only on the remote store** marks a snapshot that the local store does not have, such as those of a drive you replaced. A [pinned](retention.md#pin-a-snapshot) one has its note.
- **When it cannot look**, the page says why, such as a machine that is off, and keeps what it showed. **Try again** asks once more, and **Test the connection** leads to the [Machines page](ssh-keys.md). After 20 seconds without an answer it gives up.
- **It only reads.** Nothing on the remote store changes.
- **Download** a file or a folder as from the local store. It is sent on while it is read, so it needs no room on this server, and goes at the speed of the connection. When the connection breaks, your browser shows that the download failed: start it again.
- **Restore** puts a file or folder [back where it came from](#putting-back-from-the-remote-store).

When the drive of the local store [is not mounted](monitoring.md#drive-not-mounted), the Snapshots pages say so and lead to the remote store. The dates on the [space page](space.md#the-remote-store) of the remote store open their files too.

### The size of the snapshots

**:lucide-chart-bar: What each snapshot added**, above the list of a task's snapshots, says how much came in with the daily, weekly, monthly and yearly ones. Click it to open the chart, which shows which snapshots are the large ones; your browser remembers whether it was open. It is there once the space was counted, after a backup.

![What each snapshot added, a bar per snapshot in the colour of the rule that keeps it, with the total per rule](../images/screens/snapshot-chart-light.webp#only-light){ .screenshot loading=lazy }
![What each snapshot added, a bar per snapshot in the colour of the rule that keeps it, with the total per rule](../images/screens/snapshot-chart-dark.webp#only-dark){ .screenshot loading=lazy }

- **The length** of a bar is what the snapshot added: the files that were new or changed since the snapshot before it, as in the *Added* column. A weekly or monthly bar is often longer than a daily one, as it covers the changes of more days.
- **The colour** is the [rule](retention.md) that keeps the snapshot. When more than one does, it is the one that keeps it longest. A [pinned](retention.md#pin-a-snapshot) snapshot has a colour of its own.
- **Point at a bar**, tap it or go to it with Tab for its other figures: its size as a full copy, what deleting it would free, and until when it is kept.
- **The oldest snapshot** holds everything for the first time. When its bar is more than three times as long as the next one, it is cut off, with a gap across it, so the others can still be told apart; the size next to it is the whole size.
- **The totals**, next to the title, are what the snapshots of each rule added together. It is not what you would win without that rule: later snapshots share the files. What deleting one snapshot frees is with its bar, and on the [space page](space.md).

The figures are those of the last count. A snapshot made since then says *Not counted yet*.

### Finding a file

When you do not know which snapshot still has a file, or when it changed, **Find a file in all snapshots**, above a task's list of snapshots, searches every snapshot of the task for files whose name holds what you type, such as `invoice` or `.xlsx`; upper and lower case do not matter.

![A file found in all snapshots: its versions, and the snapshots that hold each](../images/screens/find-light.webp#only-light){ .screenshot loading=lazy }
![A file found in all snapshots: its versions, and the snapshots that hold each](../images/screens/find-dark.webp#only-dark){ .screenshot loading=lazy }

Each file found is listed with its path and its **versions**: the snapshots that hold the same file, such as *2026-03-01 to 2026-04-17*, with its size and when it was last changed, a link to its folder in the last of those snapshots, and a download. A new version starts where the file changed: its content, but also only its permissions or owner, as a snapshot then holds a new copy of it. A file that was gone from a snapshot and came back starts a new range too.

The search walks the snapshots oldest first, and the results grow as it goes: a file found in the first snapshot gets its later versions as the newer snapshots are searched. On a large task that takes a while; **:lucide-square: Stop** ends it, and keeps what was found.

- Only files are found, not folders or symbolic links, and only in complete snapshots.
- At most 1,000 files are listed; when more match, the search says how many more, so you can give more of the name.
- One search runs at a time.

### What changed between two snapshots

To see when a folder lost its files, or what a backup picked up that made it so large, open **What changed between two snapshots** above a task's list of snapshots. It compares two of them, by default the newest and the one before it. Any two can be compared; the older one is always *From*.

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

A file whose folders are gone gets them back. The restore then shows in the dashboard's card and on the [Activity page](monitoring.md#progress-view), with the files done of how many, and goes into the [run history](monitoring.md#full-history), marked *Restore*, with what it did or why it failed.

- **It checks first that it can write there.** When the source is mounted read-only, such as a Docker volume that ends in `:ro`, or the SSH user may only read, nothing is changed, and the message says which folder it cannot write to. To restore to such a source, mount it writable, or give the user write access, for as long as you need it.
- **One run at a time.** A restore does not start while a backup or another restore runs, and a scheduled backup waits until the restore has finished. A backup of the task started from the command line holds off a restore of it too.
- **A restore that fails halfway** leaves the files it already wrote, and says at which path it stopped. Running it again finishes it: files that are the same already are not written again.
- **The snapshot is not changed.** The next backup sees the restored files as any other change.
- **A whole snapshot** is not restored from here: to put a whole task back, use [`rsync`](#restore-an-entire-task-to-its-original-location). Restoring to another path or machine is done with `rsync` as well.

#### From the remote store {#putting-back-from-the-remote-store}

**Restore** next to a file or folder [on the remote store](#looking-on-the-remote-store) does the same, for when the local store is gone or no longer has the snapshot. It works while the drive of the local store is not mounted.

![Restoring a folder of the remote store, with the room it takes on this server](../images/screens/restore-remote-light.webp#only-light){ .screenshot loading=lazy }
![Restoring a folder of the remote store, with the room it takes on this server](../images/screens/restore-remote-dark.webp#only-dark){ .screenshot loading=lazy }

- **It has two steps.** *Fetch* gets everything to this server, and *restore* puts it back at the source. When the connection drops while it fetches, or a file cannot be read, nothing at the source has changed: start it again.
- **It needs room on this server** while it runs. The page says how much, and how much is free. It fetches to the local store, or to the data folder when the local store cannot be used, and removes it at the end. With too little room it does not start. A remote store that is a folder on this server needs none.
- **You can stop it while it fetches**, with **Stop the restore** on the [Activity page](monitoring.md#progress-view). Once it puts the files back, it finishes.
- **The owner** of the files is the one they have on the remote store. When the login of the remote store is not `root`, all files there belong to that login, and so do the restored ones when Mnemosynce writes them as `root`: set the owner right afterwards, with `chown`.

!!! warning "A database dump comes back as a file"

    A dump put back is a file, not the database: the task's `before_backup` command does not run. Load the dump into the database yourself; the [recipes](databases/index.md) say how for each database.

## :lucide-calendar-days: Choosing which snapshot to restore from

The [retention policy](retention.md) keeps daily, weekly, monthly and yearly snapshots. The Snapshots page lists the ones there are, or on the server:

```bash
ls /mnt/backup/local/ServerData/
```

```
2026-03-01   2026-03-31   2026-04-06   2026-04-13   2026-04-14
2026-04-15   2026-04-16   2026-04-17   2026-04-18   2026-04-19
2026-04-20
```

Pick the date that represents the state you want to restore to. The last one is the newest.

## :lucide-rotate-ccw: Restoring files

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

These are the paths as Mnemosynce sees them. With Docker, use the folders on the server that you gave the container under `volumes:`.

`-a` also copies the permissions, the times and the owner of the files.

### Restore an entire task to its original location

Copy the snapshot back to the source with `rsync`:

```bash
rsync -az --delete \
  /mnt/backup/local/ServerData/2026-04-19/ \
  /mnt/data/
```

!!! warning "--delete will remove files added after the snapshot date"
    With `--delete` the folder becomes exactly as it was in the snapshot, including removing anything that did not exist on that date. Omit it if you only want to add or update files without removing anything.

### Restore to a remote source machine

If the original source was a remote machine (`user@desktop:/home/user`), restore over SSH the same way:

```bash
rsync -az /mnt/backup/local/DesktopHome/2026-04-19/ \
      user@desktop:/home/user/
```

## :lucide-server: Restoring from the remote store

If the local backup drive is lost or damaged, restore from the remote store (`dir_backup_remote`) instead. For a file or a folder, [the web UI does it](#putting-back-from-the-remote-store); a whole snapshot is put back as here. The remote location has the same directory structure, and there too a dated folder is always a complete snapshot: the sync sends a snapshot to `.in-progress-<date>` and gives it the date only when it arrived completely.

!!! tip "A new local drive"
    After you replaced the drive, Mnemosynce first asks whether [the drive is mounted](monitoring.md#drive-not-mounted): click **Use the local store as it is** on the dashboard. A backup to a new, empty drive leaves the older snapshots on the remote store as they are. They stay there until you remove them yourself: the retention only removes what this local store sent. To have them on the new drive as well, copy the task folders back before the first backup, with `rsync -aH` so that unchanged files stay shared.

```bash
docker exec mnemosynce rsync -az \
  -e "ssh -F /data/ssh/ssh_config" \
  user@backup-host:/mnt/backup/remote/ServerData/2026-04-19/ \
  /mnt/backup/restore/ServerData/
```

It runs in the container, with the SSH settings Mnemosynce writes for its sync (`-F /data/ssh/ssh_config`): the key of the remote store, made in the web UI or mounted, and its trusted host key. It copies to a writable folder of a mount, here `/mnt/backup/restore/`, from where you put the files back as above. Without Docker, give the same `-F` with the `ssh/ssh_config` of the data folder.

## :lucide-container: Browsing a snapshot inside Docker

If Mnemosynce runs in Docker and your backup volume is mounted at `/mnt/backup`, you can browse a snapshot from outside the container without stopping it:

```bash
ls /mnt/backup/local/ServerData/2026-04-19/
```

It is an ordinary folder on the server, so you need not be in the container.

## :lucide-circle-slash: What is not in the backup

What you left out with `excludes` in the [configuration](configuration.md#task-fields) was never copied, and cannot be restored. Check your configuration if an expected file is missing from a snapshot.

## :lucide-corner-down-right: On a page of its own {#moved}

- [Checking a snapshot](checking.md){ #checking-a-snapshot }, with [the monthly check](checking.md#the-monthly-check){ #the-monthly-check } and [its emails](checking.md#emails){ #emails }
