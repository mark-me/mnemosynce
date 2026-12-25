---
icon: lucide/server
---

# More than one remote store

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| None | Not planned | [#195](https://github.com/mark-me/mnemosynce/issues/195) | [The remote store's key](remote-store-key.md), [Where the space goes](storage-insight.md), [Check a snapshot](snapshot-check.md), [Data model](../../developer/data-model.md) |

!!! note "Not planned"
    There is no use case for it at the moment: the one remote store gives every task its second copy. The design is kept for when one of the [use cases](#use-cases) comes up. The idea is on the [ideas](../ideas.md#backups) page.

## Why

Every task goes to the same remote store. The photos and the paperwork deserve a second copy at another address, while a folder of downloads needs none, and a remote store with little space cannot take everything.

## Use cases

One home as the example: a server with four tasks (`photos`, `documents`, `nextcloud` and `downloads`), a NAS in the same house, and a small computer with a drive at the parents' house.

### 1. The photos survive a fire {#survive-a-fire}

The NAS stands in the same house as the server. A fire, a burglary or a lightning strike can take both, and with them every copy.

- **Wanted:** `photos` and `documents` go to the NAS and to the parents' house, every night, without looking after it.
- **Now:** one remote store, so it is the NAS or the parents' house. The NAS is quick to restore from, the parents' house is safe from the fire.
- **It takes:** more than one store for a task. When the parents' internet is down, the NAS still gets its copy, and the report says which of the two is missing.

### 2. Not everything is worth a second copy {#not-worth-a-copy}

`downloads` is large and can be fetched again. A snapshot on the server helps against a file deleted by mistake, and that is enough.

- **Wanted:** `downloads` keeps its local snapshots and goes nowhere else.
- **Now:** every task goes to the remote store, so the downloads take space there, and time every night.
- **It takes:** a task without a remote store that counts as succeeded, and shows on the dashboard that its only copy is on this server.

### 3. The far store is small, and so is the line to it {#small-store}

The drive at the parents' house has room for the documents and the photos, not for everything. What goes there goes over the upload of the internet line.

- **Wanted:** only the tasks that matter go there, at a speed that leaves the evening's film alone. The NAS gets everything, at full speed.
- **Now:** all tasks or none, and a speed limit for all tasks or per task, which would slow down the copy to the NAS too.
- **It takes:** a choice of stores per task, a speed limit per store, and per store its space and when it will be full.

### 4. A new NAS takes over from the old one {#new-nas}

The NAS is five years old, and a new one comes in its place.

- **Wanted:** the new NAS fills up over some days while the old one keeps getting its copy. Once the new one has everything, the old one goes.
- **Now:** changing the address starts from nothing at the new one, and until that is done there is no up-to-date second copy.
- **It takes:** a store that is added gets all snapshots there are, not only the next one. The dashboard shows when it has them all. Taking a store away leaves its copies where they are.

### 5. The server is gone {#server-gone}

The server's drive breaks, or the house is not there any more. This is what the other four are for.

- **Wanted:** see which stores hold the last snapshot of `photos`, and copy it back from the nearest one that still works.
- **Now:** possible from the one remote store, with `cp` or `rsync`.
- **It takes:** each store holds complete snapshots by itself, in the same plain folders, and needs none of the other stores. The guide says how to restore from any of them, also without Mnemosynce.

### What each one needs

| Use case | Several stores per task | No store for a task | Choice per task | Speed limit per store | Figures and warnings per store |
|----------|:---:|:---:|:---:|:---:|:---:|
| [1. Fire](#survive-a-fire) | ✓ | | | | ✓ |
| [2. Not worth a copy](#not-worth-a-copy) | | ✓ | ✓ | | |
| [3. Small store](#small-store) | ✓ | | ✓ | ✓ | ✓ |
| [4. New NAS](#new-nas) | ✓ | | | | ✓ |
| [5. Server gone](#server-gone) | ✓ | | | | ✓ |

### A drive that is not always there {#drive-not-always-there}

A sixth case is close to these, but asks for something else: a USB drive that is connected once a week and then goes in a drawer, out of reach of a break-in or ransomware. By the rules below, every run without the drive would fail and be reported, six days out of seven. It needs a store that *may* be away for some days, which the other cases do not. See the [open questions](#open-questions).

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
- Where does a task go that chooses nothing, once there are more stores? The proposal is to `dir_backup_remote` only, so that a small store that is added does not get everything ([use case 3](#small-store)).
- Does a store that may be away for some days ([the drive in the drawer](#drive-not-always-there)) belong to this feature? The proposal is to leave it out.
- Does the monthly check look at every store, or at one of them? Every store finds a damaged second copy, and reads each snapshot again for each store.

## Done when

- [ ] A task can go to one, several or no remote stores, set in the file and in the task form
- [ ] A configuration and run history of version 1.0 work unchanged, in the upgrade test
- [ ] A store that cannot be reached does not keep the others from their copy, and is named in the report
- [ ] The space, the pace, the warnings and the checks work per store
- [ ] An export and import keep the stores and their keys
- [ ] The guides on the configuration, monitoring and restoring describe it
