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

None at the moment.

## ⏰ Scheduling {#scheduling}

None at the moment.

## 🔌 Connections and setup {#connections}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| When the setup wizard's editor refuses what you save, you get the ordinary Configuration page instead of the wizard. | Low | What you typed and what is wrong with it are there. Open the web UI again after saving to go on with the setup. | [Setup wizard](../user/setup-wizard.md#write-the-yaml-yourself), [#304](https://github.com/mark-me/mnemosynce/issues/304) |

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
