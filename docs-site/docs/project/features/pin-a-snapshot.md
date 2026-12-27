---
icon: lucide/pin
---

# Pin a snapshot

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.9.0](../changelog.md#v190) | Released | [#335](https://github.com/mark-me/mnemosynce/issues/335) | [Retention policy](../../user/retention.md), [A retention policy you can set](set-the-retention.md), [D1](../decisions.md#d1) |

## Why

Some snapshots matter more than their date says: the one from just before a large upgrade, or the last one with everything in it before you cleaned up. The retention does not know that, and removes it when its week is over. The only way to keep it now is to copy it somewhere else by hand.

## What you see

On the Snapshots page of a task, each snapshot has **Pin**:

- **A note** can go with it, such as *before the upgrade to 31*. It shows next to the snapshot, with a badge **Pinned**.
- **Unpin** lets it go. When no rule of the retention keeps it any more, the page says first that the next backup removes it.
- **Pinning the snapshot of today** says that the task makes no other backup today.

## Rules

### What a pin does

- **The retention leaves a pinned snapshot**, until you unpin it, whatever the policy is. It counts for the rules as any other: a pin does not make the retention keep another one less.
- **On the remote store it stays too**, as the sync only removes there what the local store no longer has.
- **It holds its space.** *Where the space goes* shows it as pinned, with what removing it would free.
- **A pin changes nothing in the snapshot**: it stays a plain folder, to restore from with `cp`.
- **A pinned snapshot that you remove by hand** is gone, and its pin with it.

### A pinned snapshot of today

A second backup on a day takes the place of the snapshot made earlier that day. With a pin it does not:

- **The task makes no new backup that day**, by the schedule or by hand, and its command before the backup does not run. The snapshot stays as it was when you pinned it.
- **It is not a failure.** The history, the progress and the report say that no backup was made, as the snapshot of that day is pinned. The retention and the sync go on, so a snapshot that did not reach the remote store yet still goes there.
- **From the next day on** the backups go on as usual. Unpinned on the same day, the next backup of that day replaces it again.
- **While a backup of the task runs**, its snapshots cannot be pinned or unpinned: the page says to try again when it is done.

### Where it is kept

- **In a small file in the task's folder**, next to its snapshots, with the dates and the notes. It goes to the remote store with the next backup, so it is still there when the server is lost.
- **A new or empty local store does not remove the pins on the remote store**, as it does not remove the snapshots there.
- **When the file cannot be read**, the retention removes nothing, and the run fails with the reason. Removing a snapshot that was pinned cannot be undone.
- **An older version does not know pins**, and its retention removes a pinned snapshot. The guide says so, for whoever goes back.

## Not included

- A pin that ends by itself on a date.
- Pinning a snapshot that is only on the remote store.
- Making a snapshot with a name of its own, or more than one a day: a snapshot is a day.

## Done when

- [x] A pinned snapshot stays through the retention, here and on the remote store, with every policy, and goes after it was unpinned
- [x] A backup on the day of a pinned snapshot leaves it as it is, and the history, the report and the progress say why there was no new one
- [x] The pins reach the remote store, and a new local store does not remove them there
- [x] A file with pins that cannot be read removes nothing, and is told
- [x] The Snapshots page pins and unpins, with a note, and says what each means before it happens, with a keyboard and a screen reader too
- [x] The guide describes it, with screenshots, and the web UI has it in Dutch
