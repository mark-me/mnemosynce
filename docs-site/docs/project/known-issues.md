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
| A user or host with a dash in front in a source or the remote store, such as `-x@pc:/folder`, is passed on to the SSH command, which can read it as an option. | Low | Such a login has never worked. Only someone who can change the configuration can put it there, and they can already set commands that run on the server. | [Backup engine](../developer/backup-engine.md), [#298](https://github.com/mark-me/mnemosynce/issues/298) |

## ⏰ Scheduling {#scheduling}

None at the moment.

## 🔌 Connections and setup {#connections}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The connection test does not find a folder that starts with `~`, such as `me@pc:~/photos`, while its backup works. **Make the folder** in the setup wizard then makes a folder that is really named `~`. | Low | A test that fails, or passes on the wrong folder. The backups are right. Until it is fixed, write the full path. | [Source paths](../user/configuration.md#source-path-formats), [#294](https://github.com/mark-me/mnemosynce/issues/294) |

## 📧 Email reports {#email}

None at the moment.

## 🌐 Web UI {#web-ui}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| When a backup fails, the recent runs on the dashboard show the steps after it, which were skipped, as failed too. | Low | It looks as if more went wrong than did. The history shows them as *Skipped*. | [Monitoring](../user/monitoring.md#dashboard), [#283](https://github.com/mark-me/mnemosynce/issues/283) |

## 🐳 Docker image {#docker}

None at the moment.

## 🧰 Developing Mnemosynce {#development}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Pillow, the package the script for the user guide's screenshots uses, can crash on a crafted image in its `ImageMath` part ([CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)). There is no Pillow release with a fix yet. | Low | None for a running Mnemosynce: Pillow is not in the Docker image, and the script does not use `ImageMath`. | [#180](https://github.com/mark-me/mnemosynce/issues/180) |
