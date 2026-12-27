---
icon: lucide/file-stack
---

# Large files that keep changing

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.9.0](../roadmap.md#v190) | In progress | [#381](https://github.com/mark-me/mnemosynce/issues/381) | [Recognise a database or an app](recognise-databases.md), [A retention policy you can set](set-the-retention.md), [Where the space goes](storage-insight.md) |

## Why

A snapshot keeps a file that did not change once, and a file that changed again as a whole. For most files that is fine. The disk of a virtual machine of 60 GB changes a little every day, so it takes 60 GB more every day, here and on the remote store. Nothing says so while the task is made, and later the space page shows that the snapshots are large, not which file does it.

Tools with a format of their own keep only the parts that changed. Mnemosynce keeps [plain folders](../decisions.md#d1), and can then do so only on a file system that lets files share their parts, such as Btrfs, which is [an idea](../ideas.md#share-unchanged-parts) and not part of this. On every file system it can find such files, say what they cost, and ask what you want.

## What you see

Below the source in the task form, next to the databases that were found:

> **`vm/windows.qcow2` is kept again every day.** It is 60 GB, and changed in 6 of the last 7 snapshots. Its copies take 410 GB on the local store, and as much on the remote store.
>
> Do you want to leave it out? There is then no backup of this file. Older snapshots keep it until they are removed.
>
> **Leave it out** · **Keep it** · What else you can do

- **Leave it out** adds the file to what the task leaves out. You see it in the form, and nothing changes until you save the task.
- **Keep it** leaves the file in the backup, and it is not named again. The form shows it among what you chose to keep, where you can take that back.
- **Doing nothing** keeps it in the backup too, and the question comes back the next time.
- **What else you can do** opens the guide, with the other ways:
    - A task of its own for the file, with [a retention](set-the-retention.md) that keeps only a few days.
    - For a virtual machine: a backup from inside it, as a machine of its own. A copy of the disk of a running machine may not work after a restore anyway.

### Where it looks {#where-it-looks}

- **The task form**, when you open it and when you change the source, and with *Look again*.
- **The setup wizard**, at the steps where it looks for databases.
- **The Tasks page**: the button that looks for databases in every task finds these files in the same look. It gets a name that covers both.
- **The space page of a task**, which names the files that are kept again and again, with a link to the form.

## Rules

### What is a candidate

- **From the snapshots, once there are at least 3.** A file of 1 GB or more that differs from the snapshot before in at least half of the last 7, and at least twice. Of a file that is newer than that, only the snapshots that have it count. This is what really happened, so it needs no guess, and it tells what the copies take.
- **From the source, when there are fewer.** A file of 1 GB or more that is a virtual disk, by its name and its first bytes, such as `.qcow2`, `.vmdk`, `.vdi` or `.vhdx`. It then says that the file *probably* changes every day, and what it would take in a week.
- **Large and new is not enough.** A film that came yesterday is large and changed lately, and will never change again. It is not named.
- **A file with another name each day** is not one either, such as an export with the date in its name: the retention removes those as it does everything.

### Asking

- **It never leaves anything out by itself**, and always says that there is then no backup of the file.
- **The dump that a task makes is never proposed**: it is large and new each day, and it is the backup of the database.
- **A database goes first.** What a [proposal for a database](recognise-databases.md) covers already is not named a second time.
- **What the task leaves out already** is not named, nor is a file you chose to keep.
- **What you keep is in the configuration**, as one more optional field of the task with the paths of those files. It changes nothing in the backup: without the field, or in an older version, everything is backed up as now.
- **Exactly that file is left out**, by its full path in the source, also when its name has a space, a star or a bracket.
- **At most 10 are shown** per task, the most expensive first, and how many more there are.

### Looking

- **It only reads**, installs nothing on another machine ([D2](../decisions.md#d2)), and does not follow links.
- **It does not hold you up.** The form can be used and saved meanwhile. Looking in the source shares the 10 seconds and the 4 folders deep of the look for databases, and it says what it did not see. What it knows from the snapshots is there at once, also when the other machine is off.
- **The snapshots are not read an extra time.** After each backup, Mnemosynce already goes through every file to [count the space](storage-insight.md), and notes these files as it goes. What the form says is thus from the last backup.
- **The size is what the file takes on the disk**, as a virtual disk can say that it is larger than it is.
- **The remote store is not looked at**: it has the same snapshots, so it takes as much.

## Not included

- Keeping only the parts that changed. On most file systems that needs a format of its own, which [D1](../decisions.md#d1) rules out; on some it can be done with plain folders, which is [an idea](../ideas.md#share-unchanged-parts).
- Removing the file from the snapshots there are. The retention does that in time, and a snapshot stays as it was made.
- A warning on the dashboard or in an email. The [warning for a store that gets full](storage-insight.md) is there already.
- Making the task of its own with one click: the guide says how.
- Many small files that change every day together. They take space too, and leaving them out is rarely right.

## In parts

1. The look for databases split in looking in a source and recognising a database, with nothing changed in what it does.
2. Finding the files: in the snapshots while the space is counted, and in the source.
3. The task form with its two choices, the setup wizard and the Tasks page, with the guide.
4. The space page.

What the parts use of the code there is, and where each thing belongs, is in the issue.

It comes after the [retention per task](set-the-retention.md), as a task of its own that keeps a few days is the best answer for a file you do not want to lose.

## Open questions

- Whether 1 GB and half of the snapshots are the right limits. They are tried on real snapshots while it is built.

## Done when

- [ ] A file that changes from snapshot to snapshot is found from the snapshots, with what its copies take; a large file that never changes is not
- [ ] A virtual disk in a source without snapshots is recognised, over SSH and on this server, tested with files made by the real tools
- [ ] Each candidate says what leaving it out means, and nothing is left out without a click and a save
- [ ] **Keep it** is saved with the task, stops the question for that file alone, and can be taken back; a configuration without the field works as before
- [ ] The snapshots are not gone through a second time, and counting the space takes no noticeably longer
- [ ] A name with a space, a star or a bracket is left out, and only that file, tested with a real backup
- [ ] The dump of a task, and what a database proposal covers already, is never proposed
- [ ] The task form, the setup wizard, the Tasks page and the space page show it, with a keyboard and a screen reader too
- [ ] A look at a large or slow source ends in time, and says what it did not see
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
