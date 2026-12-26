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

- Planning the backups and running them in two modules, with nothing changed in what they do · [Design](features/planning-and-running.md) · [#346](https://github.com/mark-me/mnemosynce/issues/346)
- One page for the machines, with the key, the host key and the test of each, instead of *SSH Keys* and *Connections* · [Design](features/one-page-for-the-machines.md) · [#347](https://github.com/mark-me/mnemosynce/issues/347)
- One table on the space page, with a choice between the local and the remote store · [Design](features/one-space-table.md) · [#348](https://github.com/mark-me/mnemosynce/issues/348)
- Shorter forms for a task and the general settings, with what you rarely set folded · [Design](features/shorter-forms.md) · [#349](https://github.com/mark-me/mnemosynce/issues/349)

### 📬 v1.8.0 · In your language {#v180}

What Mnemosynce sends is in the language you choose, as the web UI is already.

- Emails and notifications in Dutch or English, with a setting for it · [Design](features/emails-in-your-language.md) · [#350](https://github.com/mark-me/mnemosynce/issues/350)

### 🗓️ v1.9.0 · Choose what is kept {#v190}

How long a snapshot stays is fixed, and the same for everything. You decide it, per task when you want to, and set the ones that matter apart.

- A retention policy you can set, for all tasks and per task, which says what would be removed before you save it · [Design](features/set-the-retention.md) · [#334](https://github.com/mark-me/mnemosynce/issues/334)
- Pin a snapshot, and it stays until you let it go · [Design](features/pin-a-snapshot.md) · [#335](https://github.com/mark-me/mnemosynce/issues/335)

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

**Everything comes back, also when the server is gone.** Version 1 is about making backups you can rely on. Version 2 is about coming back from them: you install Mnemosynce on a new machine, point it to the remote store, and are led from there.

- **A new server finds its way back**: Mnemosynce recognises the remote store of another installation, and takes over its tasks, settings and snapshots, from [the copy that v1.11.0 puts there](features/settings-on-the-remote-store.md). A new local drive gets every snapshot back the same way.
- **Apps come back too**: a database or an app is put back step by step, not only its files.

This is a point on the horizon, not a plan with a date. Releases with other things come in between, and what helps on the way comes earlier when it is ready. The directions on the way, in an order that can change:

| Release | Direction |
| ------- | --------- |
| v1.7.0 | [Calmer settings](#v170), planned above |
| v1.8.0 | [In your language](#v180), planned above |
| v1.9.0 | [Choose what is kept](#v190), planned above |
| v1.10.0 | [Back from the second copy](#v1100), planned above |
| v1.11.0 | [Ready for the day it goes wrong](#v1110), planned above |
| **v2.0.0** | [Recover the whole server](ideas.md#restoring) |

A direction gets its design and its issues when its release comes near. The snapshots stay [plain folders](decisions.md#d1), and a configuration and snapshots of version 1 keep working in version 2. Should something that [stays stable](../user/updating.md#what-stays-stable) have to change after all, version 2 is the place for it.

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
