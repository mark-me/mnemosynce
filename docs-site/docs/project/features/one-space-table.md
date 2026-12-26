---
icon: lucide/table-2
---

# One table for the space

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.7.0](../changelog.md#v170) | Released in v1.7.0: [#374](https://github.com/mark-me/mnemosynce/pull/374) | [#348](https://github.com/mark-me/mnemosynce/issues/348) | [Where the space goes](storage-insight.md), [A calmer Snapshots page](calmer-snapshots.md), [Browse the remote store](browse-the-remote-store.md) |

## Why

*Where the space goes* shows the same four figures and the same table twice: first for the local store, and below it for the remote one. With a few dozen snapshots the second table is far down the page, and easily missed.

## What you see

- **A choice at the top: Local store or Remote store.** Below it are the four figures and one table, of the store you chose.
- **What could not be counted on the remote store** shows with the remote store, and a mark on the choice says so while you look at the local one.

## Rules

- **It opens with the local store**, and a link can open it with the remote one, as the one in the dashboard's card of that store does.
- **The choice is in the address**, so going back, reloading and a bookmark keep it. It works without JavaScript.
- **The figures stay the same**, and so does when they are counted.
- **A snapshot of the local store links to its files**, as now. One on the remote store does so from v1.10.0, which can [browse there](browse-the-remote-store.md).
- **A store that has not been counted yet** can be chosen, and says when it will be.

## Not included

- Comparing the two stores side by side: whether they are the same is what the [monthly check](../../user/checking.md) tells.
- Remembering the choice for a next visit.

## Done when

- [x] The page has one set of figures and one table, for the store that is chosen
- [x] The links to the space of the remote store open it with that store
- [x] A count that failed on the remote store is noticed from the local one too
- [x] It works with the keyboard, a screen reader and on a phone
- [x] The guide describes it, with new screenshots, and the web UI has it in Dutch
