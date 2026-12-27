---
icon: lucide/siren
---

# An alarm for unusual changes

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.12.0](../roadmap.md#v1120) | Planned | [#446](https://github.com/mark-me/mnemosynce/issues/446) | [What changed between snapshots](snapshot-changes.md), [Pin a snapshot](pin-a-snapshot.md), [Retention policy](../../user/retention.md) |

## Why

A backup copies what is there. When half of your photos were removed by mistake, the backup of that night succeeds like any other, and nothing says that something is wrong. The snapshots from before still have the photos, but the retention goes on: after a week the daily ones are gone, and what was added since the last weekly or monthly one is gone with them.

A source without any file is refused already, as its drive is probably not mounted. A source that lost a part of its files is not.

## What you see

After a backup in which many files are gone, an email and a notification say so at once, and the dashboard shows it:

> **Photos: 12,400 of the 48,000 files are gone since 2026-12-26.** Most of them were in `2019/` and `2020/`.
>
> The backup was made. The old snapshots of this task stay until you say whether this is right.
>
> **See what is gone** · **This is right**

- **See what is gone** opens [what changed between the two snapshots](snapshot-changes.md). From there you go to the snapshot that still has the files, to put them back.
- **This is right** ends the alarm. It says first which snapshots the next backup then removes.
- **Doing nothing** keeps the old snapshots, and the alarm.

## Rules

### When it goes off

- **It counts files that are gone**: in the newest snapshot from before, and not in the new one. It goes off when they are at least a quarter of the files, and at least 100.
- **A file that moved is not gone**: one with the same size and the same time somewhere else in the new snapshot does not count. Renaming a folder with photos gives no alarm.
- **What the task leaves out does not count**, so a new line in its `excludes` gives no alarm. Nor is there one when the task got another source, or has no snapshot to compare with.
- **It can be switched off per task**, for a folder where files come and go by the thousands, such as downloads. It is on for every other task, also after an update.

### While it is on

- **The retention removes nothing of that task**, here or on the remote store. Other tasks go on as usual.
- **The backups and the sync go on.** The new snapshot is a good copy of what is there now, and the run succeeded.
- **A backup later on the same day does not replace a snapshot that has more.** When the alarm goes off for a second backup of a day, the snapshot made earlier that day stays, as a [pinned one](pin-a-snapshot.md) does.
- **It stays until you answer**, also after a restart and when the next backups change little. When the files are back in a later backup, it ends by itself, and says so.
- **It is repeated every three days**, as the other warnings are.
- **The store fills up faster** while nothing is removed. The warning for a store that gets full then names the task that is waiting for your answer.

### Safe when something fails

- **It looks before the retention runs**, so nothing is removed that it would have kept.
- **When it cannot compare the two snapshots**, the retention of that task removes nothing in that run, and the report says why.
- **It only reads.** It changes nothing in a snapshot, and never puts a file back by itself.
- **An older version does not know the alarm**, and its retention removes the old snapshots. The guide says so, for whoever goes back.

## Not included

- Files that all changed at once, as ransomware does. That is among the [ideas](../ideas.md#all-changed-at-once).
- Stopping the backup, or refusing the new snapshot.
- Numbers of your own for when it goes off.
- Files that go a few at a time, over many days.

## Open questions

- Whether a quarter and 100 files are the right limits. They are tried on real snapshots while it is built.
- Whether a folder should count by itself: a task with many small files can lose all its photos without reaching a quarter.

## Done when

- [ ] A backup in which at least a quarter of the files is gone gives the alarm; moved files, a new exclude and another source do not, with a test for each
- [ ] While it is on, the retention removes nothing of that task here and on the remote store, also after a restart, and other tasks go on
- [ ] A second backup on a day does not replace a snapshot that has the files, with a test
- [ ] It ends with **This is right**, after saying what the next backup removes, and by itself when the files are back
- [ ] It is emailed and notified at once and repeated, and the dashboard and the report show it
- [ ] When the snapshots cannot be compared, nothing is removed, and the report says why
- [ ] It can be switched off per task, and a configuration without the setting works as before
- [ ] Comparing takes no noticeably longer than a backup without it, tried on a large task
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
