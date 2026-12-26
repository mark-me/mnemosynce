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
| With only a key that is mounted into the container, the setup checklist on the dashboard says that the **SSH Key** is missing. | Low | None: the backups and the sync use the key. | [#367](https://github.com/mark-me/mnemosynce/issues/367) |

## 📧 Email reports {#email}

None at the moment.

## 🌐 Web UI {#web-ui}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| A check that you stop yourself shows as **Failed** on the progress view and the dashboard, where a backup that you stop shows as *Stopped*. | Low | None: the history says that it was stopped, and nothing is emailed. | [#365](https://github.com/mark-me/mnemosynce/issues/365) |

## 🐳 Docker image {#docker}

None at the moment.

## 🧰 Developing Mnemosynce {#development}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Pillow, the package the script for the user guide's screenshots uses, can crash on a crafted image in its `ImageMath` part ([CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)). There is no Pillow release with a fix yet. | Low | None for a running Mnemosynce: Pillow is not in the Docker image, and the script does not use `ImageMath`. | [#180](https://github.com/mark-me/mnemosynce/issues/180) |
