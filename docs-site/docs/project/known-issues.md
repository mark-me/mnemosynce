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
| A configuration that is refused as a whole, such as with two tasks of the same name, stops every backup, and nobody is told at once. The web UI does not save such a configuration, so this takes a change to the file itself. | Low | No task runs. The log says why; an email or notification only comes when the backups are late. | [#244](https://github.com/mark-me/mnemosynce/issues/244) |
| A store that lies in the source is copied into each snapshot when the two are mounted under different paths, such as `/srv` as `/source` and `/srv/backups` as `/backups` in Docker. | Low | The store grows ever faster. An exclude for the folder of the store prevents it. | [#245](https://github.com/mark-me/mnemosynce/issues/245) |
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
