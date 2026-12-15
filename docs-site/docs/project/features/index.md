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
| **Released** | In a release; the page then describes what was released |

Later the features may move to GitHub Projects: one page becomes one issue, and its *Done when* list the issue's task list.

## 🗓️ Features by release {#features}

| Release | Feature | Status |
| ------- | ------- | ------ |
| v0.5.0 | [A command before the backup](before-backup.md) | In progress |
| v0.5.0 | [A running backup on the dashboard](running-backup.md) | In review |
| v0.6.0 | [Snapshots you can trust](reliable-snapshots.md) | Planned |
| v0.6.0 | [Interrupted and missed runs](interrupted-and-missed-runs.md) | Planned |
| v0.6.0 | [Hosts that do not answer ping](hosts-without-ping.md) | Planned |
| v0.6.0 | [The time zone of schedules](schedule-time-zone.md) | Planned |
| v0.7.0 | [Email through any server, when you want it](email-reports.md) | Planned |
| v0.7.0 | [A warning when backups stopped](stale-backup-warning.md) | Planned |
| v0.7.0 | [A web UI without internet](offline-web-ui.md) | Planned |
| v0.8.0 | [Where the space goes](storage-insight.md) | Planned |
| v1.0.0 | [What stays stable](stability-promise.md) | Planned |
