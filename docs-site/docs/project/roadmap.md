---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands. A known issue without a release is under [Not planned yet](#not-planned).

### 🧘 v1.7.0 · Calmer settings {#v170}

The settings ask for less: what belongs together is on one page, and what you rarely set is out of the way. It is what was left of the review for [v1.5.0](changelog.md#v150).

- ✅ Planning the backups and running them in two modules, with nothing changed in what they do · [Design](features/planning-and-running.md) · [#346](https://github.com/mark-me/mnemosynce/issues/346)
- ✅ A stop between two tasks of the monthly check that is not lost · [#361](https://github.com/mark-me/mnemosynce/issues/361)
- ✅ A check you stopped that does not show as failed · [#365](https://github.com/mark-me/mnemosynce/issues/365)
- ✅ A mounted key that counts as an SSH key on the dashboard · [#367](https://github.com/mark-me/mnemosynce/issues/367)
- ✅ One page for the machines, with the key, the host key and the test of each, instead of *SSH Keys* and *Connections* · [Design](features/one-page-for-the-machines.md) · [#347](https://github.com/mark-me/mnemosynce/issues/347)
- ✅ One table on the space page, with a choice between the local and the remote store · [Design](features/one-space-table.md) · [#348](https://github.com/mark-me/mnemosynce/issues/348)
- ✅ Shorter forms for a task and the general settings, with what you rarely set folded · [Design](features/shorter-forms.md) · [#349](https://github.com/mark-me/mnemosynce/issues/349)
- ✅ A menu with the history in it and the schedule under *Settings*, where the configuration file is apart, for advanced users · [Design](features/clearer-menu.md) · [#372](https://github.com/mark-me/mnemosynce/issues/372)

### 📬 v1.8.0 · In your language {#v180}

What Mnemosynce sends is in the language you choose, as the web UI is already. What it is doing and what it did are on one page.

- Emails and notifications in Dutch or English, with a setting for it · [Design](features/emails-in-your-language.md) · [#350](https://github.com/mark-me/mnemosynce/issues/350)
- One page, *Activity*, for the run that is going and the history · [Design](features/activity-page.md) · [#373](https://github.com/mark-me/mnemosynce/issues/373)

### 🗓️ v1.9.0 · Choose what is kept {#v190}

How long a snapshot stays is fixed, and the same for everything. You decide it, per task when you want to, and set the ones that matter apart. Next to it, others can help with more languages.

- A retention policy you can set, for all tasks and per task, which says what would be removed before you save it · [Design](features/set-the-retention.md) · [#334](https://github.com/mark-me/mnemosynce/issues/334)
- Pin a snapshot, and it stays until you let it go · [Design](features/pin-a-snapshot.md) · [#335](https://github.com/mark-me/mnemosynce/issues/335)
- Large files that keep changing, such as the disk of a virtual machine: Mnemosynce finds them, says what they take, and asks whether to leave them out · [Design](features/large-changing-files.md) · [#381](https://github.com/mark-me/mnemosynce/issues/381)
- More languages, translated by whoever speaks them, with a guide for it and without holding up other work · [Design](features/help-with-translations.md) · [#377](https://github.com/mark-me/mnemosynce/issues/377)

### 🛟 v1.10.0 · Back from the second copy {#v1100}

The remote store is there for the day the local one is gone. You can then look in it and take things back in the web UI, without a command line.

- Browse the snapshots on the remote store, and download from them · [Design](features/browse-the-remote-store.md) · [#341](https://github.com/mark-me/mnemosynce/issues/341)
- Put a file or folder of the remote store back where it came from · [Design](features/restore-from-the-remote-store.md) · [#342](https://github.com/mark-me/mnemosynce/issues/342)

### 🔑 v1.11.0 · Ready for the day it goes wrong {#v1110}

What a new server needs is on the remote store before the old one is gone, and Mnemosynce shows each month that things really come back.

- An encrypted copy of the settings and the keys on the remote store, kept up to date by itself · [Design](features/settings-on-the-remote-store.md) · [#344](https://github.com/mark-me/mnemosynce/issues/344)
- Try a restore each month, with a few files of each task and the copy of the settings · [Design](features/try-a-restore.md) · [#345](https://github.com/mark-me/mnemosynce/issues/345)

### 📌 Not planned yet {#not-planned}

The [known issues](known-issues.md) without a release:

- A Pillow version that does not crash on a crafted image, for the script that makes the screenshots; waits for a Pillow release with the fix · [#180](https://github.com/mark-me/mnemosynce/issues/180)

## 🔭 Where we are heading: v2.0.0 {#v200}

**The whole server comes back.** Version 1 makes backups you can rely on, and its last releases prepare for the day you need them: [v1.10.0](#v1100) takes files back from the remote store, and [v1.11.0](#v1110) keeps there what a new server needs. Version 2 puts it together: you install Mnemosynce on a new machine, and it leads you from there to a server that runs as before.

- **A new server takes over from the old one**: in the setup you say that you had Mnemosynce before, point to the remote store and type the recovery password. Your tasks, settings, keys and history come back from [the copy that is there](features/settings-on-the-remote-store.md).
- **Every snapshot comes back** from the remote store to a new local drive, also when only the drive was lost.
- **Your files go back to their sources**, task by task, in the order you choose, and you see what is done and what is still to do.

This is a point on the horizon, not a plan with a date: it gets its design and its issues when it comes near, and releases with other things can come in between. The snapshots stay [plain folders](decisions.md#d1), and a configuration and snapshots of version 1 keep working in version 2. Should something that [stays stable](../user/updating.md#what-stays-stable) have to change after all, version 2 is the place for it.

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
