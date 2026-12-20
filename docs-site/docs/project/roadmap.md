---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands.

### 📬 v0.7.0 · Hearing about problems {#v070}

- ✅ Email through any SMTP server, not only Gmail · [Design](features/email-reports.md) · [#55](https://github.com/mark-me/mnemosynce/issues/55)
- ✅ A warning when a task has had no successful backup for a number of days, whatever the reason, the strongest guard against a backup that silently stopped · [Design](features/stale-backup-warning.md) · [#56](https://github.com/mark-me/mnemosynce/issues/56)
- ✅ The choice to be emailed only when something failed, or in a weekly summary instead of after every run · [Design](features/email-reports.md) · [#55](https://github.com/mark-me/mnemosynce/issues/55)
- ✅ The report of a failed run reaches `email_admin`, which until now was named in its CC header but never sent a copy · [#114](https://github.com/mark-me/mnemosynce/issues/114)
- ✅ The last successful backup no longer counts a run whose retention or sync failed · [#118](https://github.com/mark-me/mnemosynce/issues/118)
- ✅ The web UI's styles, icons and editor served by Mnemosynce itself, so the UI works on a network without internet · [Design](features/offline-web-ui.md) · [#57](https://github.com/mark-me/mnemosynce/issues/57)
- ✅ A health check for Docker and for monitoring tools, such as Uptime Kuma, that also fails when a task has had no successful backup for too long · [Design](features/health-check.md) · [#101](https://github.com/mark-me/mnemosynce/issues/101)

The fixes for the [known issues](known-issues.md) in scheduling:

- ✅ A scheduled run that is skipped because the previous run of the task is still going is reported, like a missed run: on the dashboard and in the next report · [#90](https://github.com/mark-me/mnemosynce/issues/90)
- ✅ A cron expression with both a day of the month and a weekday runs on a day that matches either, as in cron · [#91](https://github.com/mark-me/mnemosynce/issues/91)

### 📊 v0.8.0 · Where the space goes {#v080}

Snapshots share every unchanged file through hard links, so a folder of snapshots looks far bigger than the space it takes: each snapshot seems to be a full copy, while a file that did not change is on the disk once. These show the real space ([design](features/storage-insight.md), [#58](https://github.com/mark-me/mnemosynce/issues/58)):

- Per task, the space its snapshots really take on the disk, counting a shared file once, next to the size they would take as full copies, so you see what the hard links save
- Per snapshot, what it added (the files that were new or changed since the snapshot before) and what deleting it would free (the files no other snapshot holds), so it is clear what retention keeps and what it costs
- The free space on the local store, and how fast the tasks fill it, with a warning before it runs out
- The same for the remote store, as far as it can be read over SSH
- Counted after each backup and kept with the run, not on every visit to the page: counting the files of a large task takes a while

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
