---
icon: lucide/server
---

# More than one remote store

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.3.0](../roadmap.md#v130) | Planned | [#195](https://github.com/mark-me/mnemosynce/issues/195) | [The remote store's key](remote-store-key.md), [Where the space goes](storage-insight.md), [Check a snapshot](snapshot-check.md), [Data model](../../developer/data-model.md) |

## Why

Every task goes to the same remote store. The photos and the paperwork deserve a second copy at another address, while a folder of downloads needs none, and a remote store with little space cannot take everything.

## What you see

- **A list of remote stores** in the configuration, each with a name, and per task the stores it goes to: one, several or none.
- **In the task form**, a choice of stores per task.
- **On the dashboard**, a card per store, with its space and its pace, and per task whether each store has the last snapshot.
- **On the Snapshots page**, per snapshot which stores have it, and a check against one of them.
- **In the setup and on the Connections page**, each store tested by itself.

## Rules

- **An existing configuration keeps working**, unchanged: `dir_backup_remote` is the one store every task goes to, as [what stays stable](../../user/updating.md#what-stays-stable) promises.
- **Each store is synced by itself**: when one cannot be reached, the others still get their copy.
- **A task succeeded when every store it goes to has the snapshot.** When one failed, the report names that one.
- **The warning for backups that stopped** looks at each store, so a store that has been unreachable for weeks does not hide behind one that works.
- **The history stays**: the runs, the counts of the space and the list of snapshots that were sent are kept for the store that was there.
- **A store is reached over SSH or is a local path**, as now ([D4](../decisions.md#d4)).
- **An export** to move to another server holds the stores and their keys.

## Not included

- Retention per store: every store keeps the same snapshots.
- An encrypted store, for one at someone else's house; see the [ideas](../ideas.md#backups).
- Copying from one remote store to the other.
- Browsing or restoring from a remote store in the web UI.

## Open questions

- What does the configuration look like: a list of stores next to `dir_backup_remote`, or in its place, with the old field still read?
- Are the stores synced one after the other or at the same time? One after the other is simpler, and a slow store then holds up the next.
- Can the bandwidth limit be set per store? A store at home needs none.
- What happens to the copies on a store that is taken from a task? The proposal is to leave them, and to say so.

## Done when

- [ ] A task can go to one, several or no remote stores, set in the file and in the task form
- [ ] A configuration and run history of version 1.0 work unchanged, in the upgrade test
- [ ] A store that cannot be reached does not keep the others from their copy, and is named in the report
- [ ] The space, the pace, the warnings and the checks work per store
- [ ] An export and import keep the stores and their keys
- [ ] The guides on the configuration, monitoring and restoring describe it
