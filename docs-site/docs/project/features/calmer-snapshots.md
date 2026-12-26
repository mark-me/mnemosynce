---
icon: lucide/folder-open
---

# A calmer Snapshots page

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.5.0](../changelog.md#v150) | Released in v1.5.0: [#317](https://github.com/mark-me/mnemosynce/pull/317) | [#279](https://github.com/mark-me/mnemosynce/issues/279) | [Restoring](../../user/restoring.md), [Check a snapshot](snapshot-check.md), [What changed between snapshots](snapshot-changes.md) |

## Why

The page with the snapshots of a task repeats its buttons on every line: with two years of snapshots there are about fifty, for things you rarely do. Above the list, finding a file and comparing two snapshots each take a card of their own, so the snapshots start halfway down the screen.

## What you see

- **The snapshots** higher on the page, each with its date, what it added, how long it is kept and its last check. The date opens the snapshot, as now.
- **One menu per snapshot** for the rest: check it against the remote store, check it against the source, and download it as a zip.
- **Finding a file** as one line above the list, without a card around it.
- **Comparing two snapshots** folded, as the chart of what each snapshot added already is.

### Where everything goes {#where-everything-goes}

| What you can do now | Where it is afterwards |
| ------------------- | ---------------------- |
| Open a snapshot, and restore from it | The same place |
| Find a file in all snapshots, and stop the search | The same place, in one line |
| Compare two snapshots | The same place, folded |
| See what each snapshot added | The same place |
| Check a snapshot against the remote store or the source | The menu of the snapshot |
| See the result of the last check | The same place |
| Download a snapshot as a zip | The menu of the snapshot |
| See how long a snapshot is kept, and by which rule | The same place |

## Rules

- **What cannot be done now stays in the menu**, switched off, with the reason: a check while a backup runs, or a check against the remote store of a snapshot that was not sent yet.
- **A download can start while a backup runs**, as now.
- **The menu works with a keyboard and a screen reader**, and names the snapshot it belongs to.
- **Without JavaScript nothing is lost that works without it now.** A whole snapshot then downloads from its own page, which its date opens.
- **On a phone the menu stays in sight** when the list scrolls sideways, and the totals of the chart show once it is open.
- **A link from another page** to the search or the comparison opens it, unfolded.

## Not included

- Deleting or pinning a snapshot; pinning is on the way to [version 2](../roadmap.md#v200).
- Snapshots of the remote store.

## Done when

- [x] Everything in the table above can be done in its new place, with a test for each
- [x] Each snapshot has one button
- [x] The first snapshots show without scrolling, on a computer and on a phone
- [x] The guides and screenshots of restoring and checking are updated, in the app and in Dutch
