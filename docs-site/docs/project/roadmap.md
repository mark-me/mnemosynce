---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands. A known issue without a release is under [Not planned yet](#not-planned).

### 🔑 v1.11.0 · Ready for the day it goes wrong {#v1110}

What a new server needs is on the remote store before the old one is gone, and Mnemosynce shows each month that things really come back.

- ✅ An encrypted copy of the settings and the keys on the remote store, kept up to date by itself · [Design](features/settings-on-the-remote-store.md) · [#344](https://github.com/mark-me/mnemosynce/issues/344)
- ✅ Try a restore each month, with a few files of each task, its SQLite databases and the copy of the settings · [Design](features/try-a-restore.md) · [#345](https://github.com/mark-me/mnemosynce/issues/345)

### 🧱 v1.12.0 · The parts kept apart {#v1120}

A release for the code, small and without new features. What each part may use of the others is written down and tested, before the next features are added.

- Groups of modules with a test that keeps them apart, a diagram made from the code, and a look at the whole architecture now and then · [Design](features/parts-of-the-code.md) · [#459](https://github.com/mark-me/mnemosynce/issues/459)
- What is not about making a backup out of `backup_task.py`, which takes away half of what does not fit in the groups today · [Design](features/parts-of-the-code.md#first-exceptions) · [#463](https://github.com/mark-me/mnemosynce/issues/463)
- One list of the environment variables that an export of the settings does not hold, so the pages name them all · [Known issue](known-issues.md#web-ui) · [#467](https://github.com/mark-me/mnemosynce/issues/467)

### 🚨 v1.13.0 · Notice it in time {#v1130}

A backup copies what is there, also when half of it is gone. Mnemosynce tells you, and keeps the old snapshots until you have looked. It also says when a backup suddenly grows, and when an app has no backup at all.

- An alarm when many files are gone since the backup before, with the old snapshots kept until you say that it is right · [Design](features/unusual-changes.md) · [#446](https://github.com/mark-me/mnemosynce/issues/446)
- A message when a backup adds far more than usual, with the folder it is in · [Design](features/sudden-growth.md) · [#452](https://github.com/mark-me/mnemosynce/issues/452)
- Which apps on your machines are in no backup, with a task to make or a way to say that they need none · [Design](features/apps-without-a-backup.md) · [#453](https://github.com/mark-me/mnemosynce/issues/453)

### 📌 Not planned yet {#not-planned}

- Translate in the browser, on Weblate, next to translating by pull request; waits for an account there · [Design](features/help-with-translations.md#weblate) · [#418](https://github.com/mark-me/mnemosynce/issues/418)

The [known issues](known-issues.md) without a release:

- A Pillow version that does not crash on a crafted image, for the script that makes the screenshots; waits for a Pillow release with the fix · [#180](https://github.com/mark-me/mnemosynce/issues/180)

## 🔭 Where we are heading: v2.0.0 {#v200}

**The whole server comes back.** Version 1 makes backups you can rely on, and its last releases prepare for the day you need them: [v1.10.0](changelog.md#v1100) takes files back from the remote store, and [v1.11.0](#v1110) keeps there what a new server needs. Version 2 puts it together: you install Mnemosynce on a new machine, and it leads you from there to a server that runs as before.

- **A new server takes over from the old one**: in the setup you say that you had Mnemosynce before, point to the remote store and type the recovery password. Your tasks, settings, keys and history come back from [the copy that is there](features/settings-on-the-remote-store.md).
- **Every snapshot comes back** from the remote store to a new local drive, also when only the drive was lost.
- **Your files go back to their sources**, task by task, in the order you choose, and you see what is done and what is still to do.
- **Someone else in the house can do it too**, with a [recovery plan](ideas.md#recovery-plan) on paper that says where the backups are and how to get the files back, also without Mnemosynce.

Next to that, version 2 is to take less space for **large files that change a little each day**, such as the disk of a virtual machine: it keeps only the parts that changed, on a file system where files can share their parts, such as Btrfs. The [idea](ideas.md#share-unchanged-parts) says what to look at first.

This is a point on the horizon, not a plan with a date: it gets its design and its issues when it comes near, and releases with other things can come in between. The snapshots stay [plain folders](decisions.md#d1), and a configuration and snapshots of version 1 keep working in version 2. Should something that [stays stable](../user/updating.md#what-stays-stable) have to change after all, version 2 is the place for it.

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
