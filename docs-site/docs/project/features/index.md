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
| v0.7.0 | [Email through any server, when you want it](email-reports.md) | Planned | [#55](https://github.com/mark-me/mnemosynce/issues/55) |
| v0.7.0 | [A warning when backups stopped](stale-backup-warning.md) | Planned | [#56](https://github.com/mark-me/mnemosynce/issues/56) |
| v0.7.0 | [A web UI without internet](offline-web-ui.md) | Planned | [#57](https://github.com/mark-me/mnemosynce/issues/57) |
| v0.8.0 | [Where the space goes](storage-insight.md) | Planned | [#58](https://github.com/mark-me/mnemosynce/issues/58) |
| v1.0.0 | [What stays stable](stability-promise.md) | Planned | [#59](https://github.com/mark-me/mnemosynce/issues/59) |
