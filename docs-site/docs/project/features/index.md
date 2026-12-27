---
icon: lucide/clipboard-list
---

# Functional design

What each feature on the [roadmap](../roadmap.md) does, seen from the person who uses Mnemosynce: what they see, the rules it follows, and when it is done. How it is built is up to the pull request, and described in the developer guide once it is.

## 🧭 How to read a feature {#how-to-read}

Every feature page has the same parts:

- **Release and status** at the top.
- **Why**: the problem it solves, often a [known issue](../known-issues.md).
- **What you see**: the feature as the user meets it.
- **Rules**: what it does in each case, including the awkward ones.
- **Not included**: what is left out on purpose, so the feature stays small.
- **Open questions**: choices still to make before or while it is built.
- **Done when**: the checks that say the feature is finished.

The status is one of:

| Status | Meaning |
| ------ | ------- |
| **Planned** | On the roadmap; the design may still change |
| **In progress** | Being built |
| **In review** | Built, in a pull request |
| **Done** | On `main`, comes with the next release |
| **Released** | In a release; the page then describes what was released |
| **Not planned** | Designed, and not on the roadmap; the page says why, and is kept as an [idea](../ideas.md) |

Each feature has an issue on GitHub that holds the work: its *Done when* list as a checklist, the discussion and the pull requests. The page stays the design. The [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows all issues by status and release; the [known issues](../known-issues.md) are there too, each as a sub-issue of the feature that fixes it.

## 🗓️ Features by release {#features}

| Release | Feature | Status | Issue |
| ------- | ------- | ------ | ----- |
| v0.5.0 | [A command before the backup](before-backup.md) | Released | [#49](https://github.com/mark-me/mnemosynce/issues/49) |
| v0.5.0 | [A running backup on the dashboard](running-backup.md) | Released | [#50](https://github.com/mark-me/mnemosynce/issues/50) |
| v0.6.0 | [Snapshots you can trust](reliable-snapshots.md) | Released | [#51](https://github.com/mark-me/mnemosynce/issues/51) |
| v0.6.0 | [Interrupted and missed runs](interrupted-and-missed-runs.md) | Released | [#52](https://github.com/mark-me/mnemosynce/issues/52) |
| v0.6.0 | [Hosts that do not answer ping](hosts-without-ping.md) | Released | [#53](https://github.com/mark-me/mnemosynce/issues/53) |
| v0.6.0 | [Recipes for databases and apps](database-recipes.md) | Released | [#71](https://github.com/mark-me/mnemosynce/issues/71) |
| v0.6.0 | [The time zone of schedules](schedule-time-zone.md) | Released | [#54](https://github.com/mark-me/mnemosynce/issues/54) |
| v0.7.0 | [Email through any server, when you want it](email-reports.md) | Released | [#55](https://github.com/mark-me/mnemosynce/issues/55) |
| v0.7.0 | [A warning when backups stopped](stale-backup-warning.md) | Released | [#56](https://github.com/mark-me/mnemosynce/issues/56) |
| v0.7.0 | [A web UI without internet](offline-web-ui.md) | Released | [#57](https://github.com/mark-me/mnemosynce/issues/57) |
| v0.7.0 | [A health check](health-check.md) | Released | [#101](https://github.com/mark-me/mnemosynce/issues/101) |
| v0.8.0 | [Where the space goes](storage-insight.md) | Released | [#58](https://github.com/mark-me/mnemosynce/issues/58) |
| v0.8.0 | [The help of the running version](help-in-the-app.md) | Released | [#128](https://github.com/mark-me/mnemosynce/issues/128) |
| v0.9.0 | [Browse a snapshot, and find a file](snapshot-browser.md) | Released | [#102](https://github.com/mark-me/mnemosynce/issues/102) |
| v0.9.0 | [Restore to the source](restore-to-source.md) | Released | [#103](https://github.com/mark-me/mnemosynce/issues/103) |
| v0.9.0 | [What changed between snapshots](snapshot-changes.md) | Released | [#104](https://github.com/mark-me/mnemosynce/issues/104) |
| v0.10.0 | [Check a snapshot](snapshot-check.md) | Released | [#105](https://github.com/mark-me/mnemosynce/issues/105) |
| v0.10.0 | [Ready-made dump settings](dump-settings.md) | Released | [#106](https://github.com/mark-me/mnemosynce/issues/106) |
| v0.10.0 | [A bandwidth limit for the sync](bandwidth-limit.md) | Released | [#107](https://github.com/mark-me/mnemosynce/issues/107) |
| v0.11.0 | [A form to edit tasks](task-form.md) | Released | [#108](https://github.com/mark-me/mnemosynce/issues/108) |
| v0.11.0 | [The history of the configuration](config-history.md) | Released | [#109](https://github.com/mark-me/mnemosynce/issues/109) |
| v0.11.0 | [Move to another server](move-server.md) | Released | [#110](https://github.com/mark-me/mnemosynce/issues/110) |
| v0.11.0 | [The remote store's key in the web UI](remote-store-key.md) | Released | [#111](https://github.com/mark-me/mnemosynce/issues/111) |
| v0.11.0 | [How long a snapshot is kept](retention-in-snapshots.md) | Released | [#150](https://github.com/mark-me/mnemosynce/issues/150) |
| v1.0.0 | [What stays stable](stability-promise.md) | Released | [#59](https://github.com/mark-me/mnemosynce/issues/59) |
| v1.0.0 | [Screenshots of the web UI](ui-screenshots.md) | Released | [#147](https://github.com/mark-me/mnemosynce/issues/147) |
| v1.1.0 | [Stop a running backup](stop-backup.md) | Released | [#190](https://github.com/mark-me/mnemosynce/issues/190) |
| v1.1.0 | [Push notifications](push-notifications.md) | Released | [#191](https://github.com/mark-me/mnemosynce/issues/191) |
| v1.1.0 | [The size of the snapshots in a chart](snapshot-chart.md) | Released | [#192](https://github.com/mark-me/mnemosynce/issues/192) |
| v1.1.0 | [Email through a server without a password](mail-without-password.md) | Released | [#198](https://github.com/mark-me/mnemosynce/issues/198) |
| v1.2.0 | [A web UI everyone can use](accessibility.md) | Released | [#193](https://github.com/mark-me/mnemosynce/issues/193) |
| v1.2.0 | [The web UI in your language](translations.md) | Released | [#194](https://github.com/mark-me/mnemosynce/issues/194) |
| v1.4.0 | [A form for the general settings](settings-form.md) | Released | [#250](https://github.com/mark-me/mnemosynce/issues/250) |
| v1.4.0 | [Setup without YAML](setup-without-yaml.md) | Released | [#251](https://github.com/mark-me/mnemosynce/issues/251) |
| v1.5.0 | [One place for each thing in the code](one-place-in-the-code.md) | Released | [#276](https://github.com/mark-me/mnemosynce/issues/276) |
| v1.5.0 | [A calmer Schedule page](calmer-schedule.md) | Released | [#277](https://github.com/mark-me/mnemosynce/issues/277) |
| v1.5.0 | [A dashboard that says how things are now](dashboard-now.md) | Released | [#278](https://github.com/mark-me/mnemosynce/issues/278) |
| v1.5.0 | [A calmer Snapshots page](calmer-snapshots.md) | Released | [#279](https://github.com/mark-me/mnemosynce/issues/279) |
| v1.5.0 | [Buttons and colours that mean something](buttons-and-colours.md) | Released | [#280](https://github.com/mark-me/mnemosynce/issues/280) |
| v1.6.0 | [More than one dump for a task](several-dumps.md) | Released | [#322](https://github.com/mark-me/mnemosynce/issues/322) |
| v1.6.0 | [Recognise a database or an app](recognise-databases.md) | Released | [#323](https://github.com/mark-me/mnemosynce/issues/323) |
| v1.7.0 | [Planning and running apart](planning-and-running.md) | Released | [#346](https://github.com/mark-me/mnemosynce/issues/346) |
| v1.7.0 | [One page for the machines](one-page-for-the-machines.md) | Released | [#347](https://github.com/mark-me/mnemosynce/issues/347) |
| v1.7.0 | [One table for the space](one-space-table.md) | Released | [#348](https://github.com/mark-me/mnemosynce/issues/348) |
| v1.7.0 | [Shorter forms](shorter-forms.md) | Released | [#349](https://github.com/mark-me/mnemosynce/issues/349) |
| v1.7.0 | [A menu that follows what you do](clearer-menu.md) | Released | [#372](https://github.com/mark-me/mnemosynce/issues/372) |
| v1.8.0 | [Emails and notifications in your language](emails-in-your-language.md) | Released | [#350](https://github.com/mark-me/mnemosynce/issues/350) |
| v1.8.0 | [One page for what runs and what ran](activity-page.md) | Released | [#373](https://github.com/mark-me/mnemosynce/issues/373) |
| v1.9.0 | [A retention policy you can set](set-the-retention.md) | Released | [#334](https://github.com/mark-me/mnemosynce/issues/334) |
| v1.9.0 | [Pin a snapshot](pin-a-snapshot.md) | Released | [#335](https://github.com/mark-me/mnemosynce/issues/335) |
| v1.9.0 | [Large files that keep changing](large-changing-files.md) | Released | [#381](https://github.com/mark-me/mnemosynce/issues/381) |
| v1.9.0 | [More languages, with the help of others](help-with-translations.md) | Released | [#377](https://github.com/mark-me/mnemosynce/issues/377) |
| v1.10.0 | [Browse the remote store](browse-the-remote-store.md) | Released | [#341](https://github.com/mark-me/mnemosynce/issues/341) |
| v1.10.0 | [Restore from the remote store](restore-from-the-remote-store.md) | Released | [#342](https://github.com/mark-me/mnemosynce/issues/342) |
| v1.11.0 | [The settings on the remote store](settings-on-the-remote-store.md) | Released | [#344](https://github.com/mark-me/mnemosynce/issues/344) |
| v1.11.0 | [Try a restore](try-a-restore.md) | Released | [#345](https://github.com/mark-me/mnemosynce/issues/345) |
| v1.12.0 | [The parts of the code kept apart](parts-of-the-code.md) | In progress | [#459](https://github.com/mark-me/mnemosynce/issues/459) |
| v1.13.0 | [An alarm for unusual changes](unusual-changes.md) | Planned | [#446](https://github.com/mark-me/mnemosynce/issues/446) |
| v1.13.0 | [A backup that suddenly grows](sudden-growth.md) | Planned | [#452](https://github.com/mark-me/mnemosynce/issues/452) |
| v1.13.0 | [Apps without a backup](apps-without-a-backup.md) | Planned | [#453](https://github.com/mark-me/mnemosynce/issues/453) |
| None | [More than one remote store](more-remote-stores.md) | Not planned | [#195](https://github.com/mark-me/mnemosynce/issues/195) |
