---
icon: lucide/bug
---

# Known Issues

Problems found in Mnemosynce that are not fixed yet. Each one will be fixed or, where a choice is needed first, decided; the [roadmap](roadmap.md) says in which release, for those that are planned. A fixed issue leaves this page; the fix goes into the [changelog](changelog.md).

## 🧭 How to read this page {#how-to-read}

- **Risk** is how likely the problem is to bite, and how bad it is when it does: **High**, **Medium** or **Low**.
- **Impact** says who notices it, and what they see.
- **Decision** marks an issue where the fix depends on a choice the owner of the project makes first. Some of these may turn out to be meant as they are.
- **More** links to the page that explains the part of Mnemosynce involved, and to the issue on GitHub. The issues are in the [Mnemosynce project](https://github.com/users/mark-me/projects/2), each as a sub-issue of the feature that fixes it.

## 💾 Backups and snapshots {#backups}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| An empty source, such as a drive that is not mounted, is backed up as if all is well. | High | The run succeeds. The good snapshot of that day is replaced by an empty one, on both stores, and the older ones go as the retention says. Until it is fixed, check after a restart that the drives of the sources are mounted. | [#229](https://github.com/mark-me/mnemosynce/issues/229) |
| A backup that fails does not say why, in the history or in the email report. | Medium | You see a failed step without a reason. It is in `backup.log` in the task's folder on the local store. | [#230](https://github.com/mark-me/mnemosynce/issues/230) |
| A file that disappears from the source while the backup runs makes the whole backup fail. | Medium | No new snapshot that day, for a source that is in use. The older snapshots stay. | [#231](https://github.com/mark-me/mnemosynce/issues/231) |
| The SQLite dump of a file that is not there succeeds, with an empty database. | Medium | After a mistake in the path, or when the app moved its database, the backup says it succeeded and holds no data of it. | [#232](https://github.com/mark-me/mnemosynce/issues/232) |
| An unexpected error in one task ends the whole run, and nobody is told: such as `excludes` with a number, or output of `before_backup` that is not UTF-8. | Medium | The tasks after it in the same run are not backed up, and there is no email or notification of that run. | [#233](https://github.com/mark-me/mnemosynce/issues/233) |
| The configuration takes task settings that cannot work: `excludes` as one text, a name that is a number or has a slash, and a source that has the local store in it. | Low | The wrong files are left out, the task fails, or the store grows ever faster. | [#234](https://github.com/mark-me/mnemosynce/issues/234) |
| With an apostrophe in a task's name or in the path of the local store, the retention fails and the sync does not run. | Low | The run fails every time. The local backup is made; nothing goes to the remote store. | [#235](https://github.com/mark-me/mnemosynce/issues/235) |
| Two installations of Mnemosynce on one machine block each other's backup of a task with the same name, when they run at the same time without Docker. | Low | The backup step of one of them fails, and the history does not say why. One Mnemosynce per server, or each in its own container, never meets this. | [Backup engine](../developer/backup-engine.md#one-run-per-task), [#226](https://github.com/mark-me/mnemosynce/issues/226) |

## ⏰ Scheduling {#scheduling}

None at the moment.

## 🔌 Connections and setup {#connections}

None at the moment.

## 📧 Email reports {#email}

None at the moment.

## 🌐 Web UI {#web-ui}

None at the moment.

## 🐳 Docker image {#docker}

None at the moment.

## 🧰 Developing Mnemosynce {#development}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Pillow, the package the script for the user guide's screenshots uses, can crash on a crafted image in its `ImageMath` part ([CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)). There is no Pillow release with a fix yet. | Low | None for a running Mnemosynce: Pillow is not in the Docker image, and the script does not use `ImageMath`. | [#180](https://github.com/mark-me/mnemosynce/issues/180) |
