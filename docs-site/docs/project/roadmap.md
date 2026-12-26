---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands. A known issue without a release is under [Not planned yet](#not-planned).

### 🔎 v1.6.0 · No database forgotten {#v160}

A copy of a running database looks like a backup, and may not be one. Mnemosynce sees that it is there, and proposes what to do.

- ✅ A task can make more than one dump before its backup · [Design](features/several-dumps.md) · [#322](https://github.com/mark-me/mnemosynce/issues/322)
- ✅ The task form and the setup wizard recognise a database or an app in a source, and propose its dump or recipe · [Design](features/recognise-databases.md) · [#323](https://github.com/mark-me/mnemosynce/issues/323)

### 🗓️ v1.7.0 · Choose what is kept {#v170}

How long a snapshot stays is fixed, and the same for everything. You decide it, per task when you want to, and set the ones that matter apart.

- A retention policy you can set, for all tasks and per task, which says what would be removed before you save it · [Design](features/set-the-retention.md) · [#334](https://github.com/mark-me/mnemosynce/issues/334)
- Pin a snapshot, and it stays until you let it go · [Design](features/pin-a-snapshot.md) · [#335](https://github.com/mark-me/mnemosynce/issues/335)

### 📌 Not planned yet {#not-planned}

The [known issues](known-issues.md) without a release:

- A Pillow version that does not crash on a crafted image, for the script that makes the screenshots; waits for a Pillow release with the fix · [#180](https://github.com/mark-me/mnemosynce/issues/180)

## 🔭 Where we are heading: v2.0.0 {#v200}

**Everything comes back, also when the server is gone.** Version 1 is about making backups you can rely on. Version 2 is about coming back from them: you install Mnemosynce on a new machine, point it to the remote store, and are led from there.

- **A new server finds its way back**: Mnemosynce recognises the remote store of another installation, and takes over its tasks, settings and snapshots, without an export made in time.
- **Apps come back too**: a database or an app is put back step by step, not only its files.
- **A trial restore**: now and then Mnemosynce puts something back as a test, and shows that it works.

This is a point on the horizon, not a plan with a date. Releases with other things come in between, and what helps on the way comes earlier when it is ready. The directions on the way, in an order that can change:

| Release | Direction |
| ------- | --------- |
| v1.6.0 | [No database forgotten](#v160), planned above |
| v1.7.0 | [Choose what is kept](#v170), planned above |
| v1.8.0 | [Browse and restore from the remote store](ideas.md#restoring) in the web UI |
| **v2.0.0** | [Recover the whole server](ideas.md#restoring), with a trial restore |

A direction gets its design and its issues when its release comes near. The snapshots stay [plain folders](decisions.md#d1), and a configuration and snapshots of version 1 keep working in version 2. Should something that [stays stable](../user/updating.md#what-stays-stable) have to change after all, version 2 is the place for it.

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
