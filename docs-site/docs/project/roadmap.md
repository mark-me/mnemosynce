---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands.

### 📊 v0.8.0 · Where the space goes {#v080}

Snapshots share every unchanged file through hard links, so a folder of snapshots looks far bigger than the space it takes: each snapshot seems to be a full copy, while a file that did not change is on the disk once. These show the real space ([design](features/storage-insight.md), [#58](https://github.com/mark-me/mnemosynce/issues/58)):

- ✅ Per task, the space its snapshots really take on the disk, counting a shared file once, next to the size they would take as full copies, so you see what the hard links save
- ✅ Per snapshot, what it added (the files that were new or changed since the snapshot before) and what deleting it would free (the files no other snapshot holds), so it is clear what retention keeps and what it costs
- ✅ The free space on the local store, and how fast the tasks fill it, with a warning before it runs out
- ✅ The same for the remote store, as far as it can be read over SSH
- ✅ Counted after each backup and kept with the run, not on every visit to the page: counting the files of a large task takes a while

And with it:

- ✅ The help of the running version: the image holds the user guide of its own version, and the web app serves it as its help, also without internet · [Design](features/help-in-the-app.md) · [#128](https://github.com/mark-me/mnemosynce/issues/128)

### 🗂️ v0.9.0 · Getting files back {#v090}

Getting a file back now means a shell on the server. These make it a few clicks in the web UI, without changing how snapshots are kept ([D1](decisions.md#d1)):

- Browse a snapshot: pick a task and a date, walk through its folders, and download a file, or a folder as a zip · [Design](features/snapshot-browser.md) · [#102](https://github.com/mark-me/mnemosynce/issues/102)
- Find a file in all snapshots of a task, with the dates each version was there · [Design](features/snapshot-browser.md) · [#102](https://github.com/mark-me/mnemosynce/issues/102)
- Restore a file or folder to where it came from, replacing the current version or keeping it beside it · [Design](features/restore-to-source.md) · [#103](https://github.com/mark-me/mnemosynce/issues/103)
- What changed between two snapshots: the files added, changed and removed, to see when a file changed or disappeared · [Design](features/snapshot-changes.md) · [#104](https://github.com/mark-me/mnemosynce/issues/104)

### 🛡️ v0.10.0 · Backups you can count on {#v0100}

- Check a snapshot against the remote store or the source with checksums, by hand and every month by itself: proof that a backup can be read back, not only that it was written · [Design](features/snapshot-check.md) · [#105](https://github.com/mark-me/mnemosynce/issues/105)
- Ready-made dump settings for the databases the recipes cover, such as `postgres: {container: app-db, database: app}`, instead of a command to adapt · [Design](features/dump-settings.md) · [#106](https://github.com/mark-me/mnemosynce/issues/106)
- A bandwidth limit for the sync to the remote store, so an upload does not fill the line · [Design](features/bandwidth-limit.md) · [#107](https://github.com/mark-me/mnemosynce/issues/107)

### 🛠️ v0.11.0 · Running it {#v0110}

- A form to edit tasks, next to the YAML editor, with the fields explained and checked as you type · [Design](features/task-form.md) · [#108](https://github.com/mark-me/mnemosynce/issues/108)
- The history of the configuration: every saved version kept, with its change and a way back · [Design](features/config-history.md) · [#109](https://github.com/mark-me/mnemosynce/issues/109)
- Move to another server: an export of the configuration, the keys and the history, encrypted, and an import in the setup wizard · [Design](features/move-server.md) · [#110](https://github.com/mark-me/mnemosynce/issues/110)
- The remote store's key made, installed and tested in the web UI, as the source keys are · [Design](features/remote-store-key.md) · [#111](https://github.com/mark-me/mnemosynce/issues/111)

The fix for the [known issue](known-issues.md#connections) in connections:

- Each host is offered the key that belongs to it, so a host does not refuse the login after too many keys · [#112](https://github.com/mark-me/mnemosynce/issues/112)

### 🎉 v1.0.0 · Stable {#v100}

From 1.0 on, an update does not break what you have: the configuration file, the layout of the data folder and of the snapshots, and the environment variables stay as they are, and change only in a new major version ([design](features/stability-promise.md), [#59](https://github.com/mark-me/mnemosynce/issues/59)).

- A test that upgrades the data of the previous release (configuration, schedule, setup state, run history) and checks that every task still runs
- The guides checked against the app: everything they describe works as described
- A page for self-hosters on what stays stable, and what a major version may change

## 💡 Ideas

Ideas that are not planned in a release yet, such as push notifications or a second remote store, are on the [ideas](ideas.md) page.
