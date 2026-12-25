---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands. A known issue without a release is under [Not planned yet](#not-planned).

### 🛡️ v1.3.0 · Reliable backups {#v130}

- ✅ A failed backup says why, in the history and in the report · [#230](https://github.com/mark-me/mnemosynce/issues/230)
- ✅ A file that disappears during the backup no longer makes it fail · [#231](https://github.com/mark-me/mnemosynce/issues/231)
- ✅ The SQLite dump fails when the database file is not there · [#232](https://github.com/mark-me/mnemosynce/issues/232)
- ✅ An unexpected error in one task is reported, and the other tasks still run · [#233](https://github.com/mark-me/mnemosynce/issues/233)
- ✅ The configuration refuses task settings that cannot work · [#234](https://github.com/mark-me/mnemosynce/issues/234)
- ✅ An apostrophe in a task's name or the store's path works · [#235](https://github.com/mark-me/mnemosynce/issues/235)
- ✅ Two installations on one machine can back up a task with the same name at the same time · [#226](https://github.com/mark-me/mnemosynce/issues/226)
- ✅ A configuration that is refused as a whole is told at once · [#244](https://github.com/mark-me/mnemosynce/issues/244)
- ✅ A store in the source is left out when it is mounted under another path too · [#245](https://github.com/mark-me/mnemosynce/issues/245)

### 📌 Not planned yet {#not-planned}

The [known issues](known-issues.md) without a release:

- A Pillow version that does not crash on a crafted image, for the script that makes the screenshots; waits for a Pillow release with the fix · [#180](https://github.com/mark-me/mnemosynce/issues/180)

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
