---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands. A known issue without a release is under [Not planned yet](#not-planned).

### ♿ v1.2.0 · For everyone {#v120}

- A web UI that works with a keyboard and a screen reader, with enough contrast in both themes · [Design](features/accessibility.md) · [#193](https://github.com/mark-me/mnemosynce/issues/193)
- ✅ The web UI in your language, starting with Dutch · [Design](features/translations.md) · [#194](https://github.com/mark-me/mnemosynce/issues/194)
- ✅ **Revert** in the configuration editor discards the edits instead of saving them, and **Remove** in the setup wizard removes the schedule · [#205](https://github.com/mark-me/mnemosynce/issues/205)
- ✅ A check of a snapshot that rsync could not complete always says why · [#209](https://github.com/mark-me/mnemosynce/issues/209)
- ✅ Tests that also pass just after midnight, whatever the time zone of the machine · [#212](https://github.com/mark-me/mnemosynce/issues/212)

### 🗄️ v1.3.0 · A second copy {#v130}

- More than one remote store, and a choice of stores per task · [Design](features/more-remote-stores.md) · [#195](https://github.com/mark-me/mnemosynce/issues/195)

### 📌 Not planned yet {#not-planned}

The [known issues](known-issues.md) without a release:

- A Pillow version that does not crash on a crafted image, for the script that makes the screenshots; waits for a Pillow release with the fix · [#180](https://github.com/mark-me/mnemosynce/issues/180)

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
