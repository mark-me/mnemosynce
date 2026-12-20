---
icon: lucide/git-compare
---

# What changed between snapshots

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.9.0](../roadmap.md#v090) | Planned | [#104](https://github.com/mark-me/mnemosynce/issues/104) | [Browse a snapshot](snapshot-browser.md), [Where the space goes](storage-insight.md) |

## Why

Some questions are about a change, not a file: when did this folder lose half its files, what did last night's backup pick up that made it so large, which files did a program rewrite? Each snapshot is a complete copy, so the answer is in the snapshots, but only by comparing them by hand.

## What you see

- **Compare**, on the Snapshots page: two snapshots of a task, by default the newest and the one before it.
- **The changes**, in three groups: **added**, **changed** and **removed**, each file with its path and size, and per group the number of files and their total size.
- **By folder**: the changes counted per folder, largest first, and a folder to open to see its own; a filter on a path, such as `photos/2026/`.
- **Links** from each file to its place in both snapshots, and to [find a file](snapshot-browser.md) for its whole history.

## Rules

- **Changed means a new file in the snapshot**: a file whose content, rights or owner changed is stored anew, an unchanged one is a hard link to the same file. The comparison follows that, so a change of rights only is a change too, marked as such.
- **Any two snapshots** of one task can be compared, also far apart; the older one is always on the left.
- **Computed when asked**, by walking both snapshots; on a large task that takes a while, with progress shown, and it can be stopped. Nothing is kept afterwards.
- **Read only**, and only complete snapshots, as in the [snapshot browser](snapshot-browser.md).

## Not included

- The differences inside a file.
- Comparing a snapshot with the source as it is now; [checking a snapshot](snapshot-check.md) against the source does that for content.
- Comparing two tasks.

## Done when

- [ ] Two snapshots of a task can be compared, with the added, changed and removed files and their sizes
- [ ] The changes are counted per folder and can be filtered on a path
- [ ] A change of rights or owner only shows as a change
- [ ] The restoring guide describes it
